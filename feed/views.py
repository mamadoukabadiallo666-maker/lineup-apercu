from datetime import timedelta

from django.contrib import messages as flash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from accounts.models import Follow, Friendship, Report, blocked_user_ids, friend_ids
from chat.models import Conversation, Message
from notifications.services import notify

from .forms import CommentForm, PostForm, ReelForm
from .models import (
    Comment,
    HiddenPost,
    LiveClip,
    LiveComment,
    LiveStream,
    LiveViewer,
    MutedAuthor,
    Post,
    PostImage,
    PostView,
    Reaction,
    Reel,
    ReelComment,
    ReelLike,
    ReelSave,
    ReelShare,
    SavedPost,
    Share,
)
from config.uploads import shrink_photo, validate_upload

from .services import LIVE_MAX_SECONDS, finalize_stale_live_streams, live_limit_reached, live_streams_now, publish_live_replay, visible_posts_for


def _safe_next(request, fallback):
    target = request.POST.get("next") or ""
    if target and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(target)
    return redirect(fallback)


def _pages(queryset, request, size=10):
    return Paginator(queryset, size).get_page(request.GET.get("page"))


REACTION_ORDER = ("like", "love", "haha", "wow", "sad", "angry")


def _display_name(person):
    profile = getattr(person, "profile", None)
    return getattr(profile, "name", "") or person.get_username()


def _why_text(post, user):
    """Explication réelle affichée par « Pourquoi je vois ceci »."""
    nom = _display_name(post.author)
    if user.is_authenticated and post.author_id == user.pk:
        return "C'est votre publication : elle apparaît en haut de votre propre fil."
    if post.page_id:
        return f"Cette publication vient de la page {post.page.name}, que vous suivez."
    if getattr(post, "author_is_friend", False):
        return f"{nom} est dans vos amis : ses publications apparaissent dans votre fil."
    if post.audience == "public":
        return f"{nom} a partagé cette publication en public : elle est visible par tout le monde."
    return f"{nom} a partagé cette publication avec ses amis."


def _photo_ok(champ):
    """Vrai seulement si le fichier de la photo existe vraiment sur le disque."""
    try:
        return bool(champ) and bool(getattr(champ, "name", "")) and champ.storage.exists(champ.name)
    except Exception:
        return False


def _decorate(posts, user):
    followed_ids = set()
    amis = set()
    if user.is_authenticated:
        followed_ids = set(
            Follow.objects.filter(follower=user).values_list("following_id", flat=True)
        )
        amis = set(friend_ids(user))
    for post in posts:
        post.can_delete = user.is_authenticated and post.author == user
        post.saved = (
            user.is_authenticated and SavedPost.objects.filter(post=post, user=user).exists()
        )
        post.reactions_grouped = post.reaction_summary()
        post.reaction_list = [
            (kind, post.reactions_grouped[kind])
            for kind in REACTION_ORDER
            if post.reactions_grouped.get(kind)
        ]
        post.my_reaction_kind = post.my_reaction(user)
        post.top_comments = [c for c in post.comments.all() if c.parent_id is None]
        post.author_followed = post.author_id in followed_ids
        post.author_is_friend = post.author_id in amis
        post.why_text = _why_text(post, user)
        # Une photo dont le fichier a disparu ne doit pas laisser de case vide.
        if post.pk:
            galerie = [im for im in post.extra_images.all() if _photo_ok(im.image)]
            if post.image and not _photo_ok(post.image):
                if galerie:
                    post.image = galerie[0].image
                    galerie = galerie[1:]
                else:
                    post.image = None
            post.gallery = galerie
        else:
            post.gallery = []
    return posts


FEED_PAGE_SIZE = 6
FEED_REFRESH_MAX = 30


def _feed_queryset(user):
    """Fil commun : mêmes règles de visibilité, du plus récent au plus ancien."""
    queryset = (
        visible_posts_for(user)
        .prefetch_related(
            "reactions",
            "share_records",
            "comments__author__profile",
            "comments__replies__author__profile",
            "extra_images",
        )
        .annotate(nb_comments=Count("comments", distinct=True))
    )
    if user.is_authenticated:
        queryset = queryset.exclude(hidden_by__user=user).exclude(
            author_id__in=MutedAuthor.objects.filter(
                user=user, until__gt=timezone.now()
            ).values("author_id")
        )
    return queryset


def _enregistrer_vues(posts, user):
    """Compte une vue par publication : une seule par personne et par jour."""
    try:
        if not getattr(user, "is_authenticated", False) or not posts:
            return
        from .createurs import ensure_postview_table

        ensure_postview_table()
        jour = timezone.localdate()
        ids = [p.pk for p in posts if getattr(p, "pk", None)]
        if not ids:
            return
        deja = set(
            PostView.objects.filter(viewer=user, day=jour, post_id__in=ids).values_list("post_id", flat=True)
        )
        nouveaux = [PostView(post_id=pk, viewer=user, day=jour) for pk in ids if pk not in deja]
        if nouveaux:
            PostView.objects.bulk_create(nouveaux, ignore_conflicts=True)
    except Exception:
        pass


def _feed_html(request, posts):
    liste = list(posts)
    _enregistrer_vues(liste, request.user)
    return render_to_string(
        "feed/_feed_posts.html",
        {"posts": _decorate(liste, request.user)},
        request=request,
    )


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


@login_required
def feed_refresh(request):
    """Publications parues depuis la dernière actualisation du fil (façon Facebook)."""
    queryset = _feed_queryset(request.user).order_by("-created_at", "-pk")
    after = _as_int(request.GET.get("after"))
    nouvelles = queryset.filter(pk__gt=after) if after else queryset.none()
    compte = nouvelles.count()
    posts = list(nouvelles[:FEED_REFRESH_MAX]) if compte else []
    return JsonResponse(
        {
            "count": compte,
            "shown": len(posts),
            "html": _feed_html(request, posts) if posts else "",
            "top": _as_int(queryset.values_list("pk", flat=True).first()),
        }
    )


@login_required
def feed_more(request):
    """Publications plus anciennes, chargées au défilement (comme Facebook)."""
    queryset = _feed_queryset(request.user).order_by("-created_at", "-pk")
    before = _as_int(request.GET.get("before"))
    if before:
        queryset = queryset.filter(pk__lt=before)
    posts = list(queryset[:FEED_PAGE_SIZE])
    suite = bool(posts) and queryset.filter(pk__lt=posts[-1].pk).exists()
    return JsonResponse(
        {
            "html": _feed_html(request, posts) if posts else "",
            "more": suite,
            "last": posts[-1].pk if posts else 0,
        }
    )


def _safe_next_path(request, fallback="home"):
    cible = request.POST.get("next") or ""
    if cible and url_has_allowed_host_and_scheme(
        cible, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(cible)
    return redirect(fallback)


@login_required
@require_POST
def hide_post(request, pk):
    """« Masquer cette publication » : elle disparaît du fil sans être supprimée."""
    post = get_object_or_404(visible_posts_for(request.user), pk=pk)
    HiddenPost.objects.get_or_create(user=request.user, post=post)
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True})
    flash.success(request, "Publication masquée. Vous en verrez moins comme celle-ci.")
    return _safe_next_path(request)


@login_required
@require_POST
def mute_author(request, pk):
    """Sourdine de 30 jours sur l'auteur d'une publication."""
    post = get_object_or_404(visible_posts_for(request.user), pk=pk)
    if post.author_id != request.user.pk:
        MutedAuthor.objects.update_or_create(
            user=request.user,
            author=post.author,
            defaults={"until": timezone.now() + timedelta(days=30)},
        )
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True})
    flash.success(
        request,
        f"Vous ne verrez plus les publications de {_display_name(post.author)} pendant 30 jours.",
    )
    return _safe_next_path(request)


@login_required
@require_POST
def report_post(request, pk):
    """Signaler une publication à la modération."""
    post = get_object_or_404(visible_posts_for(request.user), pk=pk)
    if post.author_id != request.user.pk:
        Report.objects.get_or_create(
            reporter=request.user,
            target=post.author,
            reason="contenu",
            defaults={"details": f"Publication #{post.pk} signalée depuis le fil."},
        )
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True})
    flash.success(request, "Merci, le signalement a été transmis à la modération.")
    return _safe_next_path(request)


def _suggestions_for(user, limit=5):
    """Personnes que vous pourriez connaître : d'abord les amis de vos amis."""
    if not user.is_authenticated:
        return []
    from collections import Counter

    amis = set(friend_ids(user))
    caches = set(blocked_user_ids(user))
    demandes = set(
        Friendship.objects.filter(requester=user).values_list("addressee_id", flat=True)
    ) | set(
        Friendship.objects.filter(addressee=user).values_list("requester_id", flat=True)
    )
    exclus = {user.pk} | amis | caches | demandes
    choisis = []
    vus = set()
    # 1) Les amis de mes amis, classés par nombre d'amis en commun.
    if amis:
        compte = Counter()
        liens = (
            Friendship.objects.filter(status=Friendship.ACCEPTED)
            .filter(Q(requester_id__in=amis) | Q(addressee_id__in=amis))
            .values_list("requester_id", "addressee_id")
        )
        for a_id, b_id in liens:
            if a_id in amis and b_id not in exclus:
                compte[b_id] += 1
            if b_id in amis and a_id not in exclus:
                compte[a_id] += 1
        ordre = [
            pk for pk, _n in sorted(compte.items(), key=lambda item: (-item[1], item[0]))
        ][:limit]
        par_pk = {
            p.pk: p
            for p in User.objects.filter(pk__in=ordre, is_active=True).select_related("profile")
        }
        for pk in ordre:
            personne = par_pk.get(pk)
            if personne is not None:
                personne.amis_communs = compte[pk]
                choisis.append(personne)
                vus.add(pk)
    # 2) À défaut : même ville, puis derniers inscrits.
    if len(choisis) < limit:
        base = (
            User.objects.filter(is_active=True)
            .exclude(pk__in=exclus | vus)
            .select_related("profile")
        )
        ville = (getattr(getattr(user, "profile", None), "city", "") or "").strip()
        if ville:
            for personne in base.filter(profile__city__iexact=ville)[: limit - len(choisis)]:
                personne.amis_communs = 0
                choisis.append(personne)
                vus.add(personne.pk)
        if len(choisis) < limit:
            for personne in base.exclude(pk__in=vus).order_by("-date_joined")[: limit - len(choisis)]:
                personne.amis_communs = 0
                choisis.append(personne)
    return choisis


def _stories_bar(user):
    """Barre de statuts en haut du fil, comme celle de Facebook."""
    try:
        from stories.views import _author_groups, _seen_ids, _visible_stories

        stories = list(_visible_stories(user).order_by("created_at"))
        seen = _seen_ids(user)
        groups = _author_groups(stories, seen, user.pk)
    except Exception:
        return {"my_card": None, "recent": []}
    my_card = None
    recent = []
    for author_id, items in groups:
        premiere = next((s for s in items if s.pk not in seen), items[0])
        card = {
            "author": items[0].author,
            "stories": items,
            "count": len(items),
            "all_seen": all(s.pk in seen for s in items),
            "start_pk": premiere.pk,
        }
        if author_id == user.pk:
            card["start_pk"] = items[0].pk
            my_card = card
        else:
            recent.append(card)
    return {"my_card": my_card, "recent": recent[:12]}


def _home_view(request):
    queryset = _feed_queryset(request.user)
    page = _pages(queryset, request)
    reels_strip = _decorate_reels(
        list(_visible_reels(request.user).order_by("-created_at")[:8]), request.user
    )
    _enregistrer_vues(list(page.object_list), request.user)
    posts_du_fil = _decorate(page.object_list, request.user)
    context = {
        "page_obj": page,
        "posts": posts_du_fil,
        "top_id": posts_du_fil[0].pk if posts_du_fil else 0,
        "reels": reels_strip,
        "live_now": live_streams_now(request.user),
        "suggestions": _suggestions_for(request.user),
        "stories_bar": _stories_bar(request.user),
        "form": PostForm(),
        "reaction_choices": Reaction._meta.get_field("kind").choices,
    }
    return render(request, "feed/home.html", context)


def home(request):
    if not request.user.is_authenticated:
        return redirect("login")
    return _home_view(request)


@login_required
def explore(request):
    queryset = (
        visible_posts_for(request.user)
        .filter(audience="public")
        .prefetch_related("reactions", "share_records", "comments__author__profile", "comments__replies__author__profile")
    )
    query = request.GET.get("q", "").strip()
    if query:
        queryset = queryset.filter(
            Q(body__icontains=query) | Q(author__username__icontains=query)
        )
    page = _pages(queryset, request)
    _enregistrer_vues(list(page.object_list), request.user)
    context = {
        "page_obj": page,
        "posts": _decorate(page.object_list, request.user),
        "query": query,
        "reaction_choices": Reaction._meta.get_field("kind").choices,
    }
    return render(request, "feed/explore.html", context)


MAX_ALBUM = 7
MAX_PHOTO_BYTES = 25 * 1024 * 1024


def _enregistrer_photos(post, fichiers):
    """Ajoute les photos d'un album (max 6 en plus de la première)."""
    index = 1
    for propre in fichiers[: MAX_ALBUM - 1]:
        if not propre:
            continue
        try:
            PostImage.objects.create(post=post, image=propre, order=index)
            index += 1
        except Exception:
            continue


@login_required
def post_create(request):
    form = PostForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        photos = []
        for fichier in request.FILES.getlist("image")[:MAX_ALBUM]:
            if not fichier:
                continue
            # Une photo trop lourde est ignorée au lieu de faire échouer l'envoi.
            if getattr(fichier, "size", 0) > MAX_PHOTO_BYTES:
                continue
            try:
                photos.append(shrink_photo(validate_upload(fichier, "image")))
            except ValidationError:
                continue
            except Exception:
                continue
        post = form.save(commit=False)
        post.author = request.user
        if photos:
            post.image = photos[0]
        post.save()
        if len(photos) > 1:
            # Si une photo de l'album échoue, la publication part quand même.
            try:
                _enregistrer_photos(post, photos[1:])
            except Exception:
                pass
        flash.success(request, "Publication envoyée.")
        return redirect("home")
    return render(request, "feed/post_form.html", {"form": form})


@login_required
def post_detail(request, pk):
    post = get_object_or_404(
        visible_posts_for(request.user).prefetch_related(
            "reactions",
            "share_records",
            "comments__author__profile",
            "comments__replies__author__profile",
            "extra_images",
        ),
        pk=pk,
    )

    comments = post.comments.filter(parent__isnull=True).select_related(
        "author", "author__profile"
    ).prefetch_related("replies__author__profile")
    _decorate([post], request.user)
    _enregistrer_vues([post], request.user)
    context = {
        "post": post,
        "comments": comments,
        "comment_form": CommentForm(),
        "reaction_choices": Reaction._meta.get_field("kind").choices,
    }
    return render(request, "feed/post_detail.html", context)


@login_required
@require_POST
def react(request, pk):
    post = get_object_or_404(visible_posts_for(request.user), pk=pk)
    kind = request.POST.get("kind", "like")
    if kind not in dict(Reaction._meta.get_field("kind").choices):
        kind = "like"

    reaction, created = Reaction.objects.get_or_create(
        post=post, user=request.user, defaults={"kind": kind}
    )
    if not created:
        if reaction.kind == kind:
            reaction.delete()
        else:
            reaction.kind = kind
            reaction.save(update_fields=["kind"])

    if created:
        notify(
            post.author,
            request.user,
            "like",
            f"{request.user.profile.name} a réagi à votre publication.",
            post.get_absolute_url(),
        )

    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse(
            {
                "reactions": post.reactions_count,
                "summary": post.reaction_summary(),
                "mine": post.my_reaction(request.user),
            }
        )
    return _safe_next(request, post.get_absolute_url())


@login_required
@require_POST
def add_comment(request, pk):
    post = get_object_or_404(visible_posts_for(request.user), pk=pk)
    form = CommentForm(request.POST)
    is_ajax = request.headers.get("x-requested-with") == "XMLHttpRequest"
    parent = None
    if request.POST.get("parent"):
        parent = post.comments.filter(pk=request.POST["parent"]).first()
    if form.is_valid():
        comment = form.save(commit=False)
        comment.post = post
        comment.author = request.user
        comment.parent = parent
        comment.save()
        notify(
            post.author,
            request.user,
            "comment",
            f"{request.user.profile.name} a commenté votre publication.",
            post.get_absolute_url(),
        )
        if parent and parent.author_id != request.user.pk and parent.author_id != post.author_id:
            notify(
                parent.author,
                request.user,
                "comment",
                f"{request.user.profile.name} a répondu à votre commentaire.",
                post.get_absolute_url(),
            )
        if is_ajax:
            comment = (
                Comment.objects.select_related("author__profile")
                .prefetch_related("replies__author__profile")
                .get(pk=comment.pk)
            )
            template_name = "feed/_reply.html" if parent else "feed/_comment.html"
            html = render_to_string(template_name, {"comment": comment}, request=request)
            return JsonResponse(
                {
                    "ok": True,
                    "id": comment.pk,
                    "parent_id": parent.pk if parent else None,
                    "html": html,
                    "comments_count": post.comments_count,
                }
            )
    else:
        if is_ajax:
            return JsonResponse(
                {"ok": False, "error": "Le commentaire est vide."}, status=400
            )
        flash.error(request, "Le commentaire est vide.")
    return redirect(post.get_absolute_url())


@login_required
@require_POST
def share_post(request, pk):
    post = get_object_or_404(visible_posts_for(request.user), pk=pk)
    target = request.POST.get("conversation")
    text = (request.POST.get("text") or "").strip()
    is_ajax = request.headers.get("x-requested-with") == "XMLHttpRequest"

    if target:
        conversation = Conversation.objects.filter(
            pk=target, participants__user=request.user
        ).first()
        if conversation:
            Message.objects.create(
                conversation=conversation,
                author=request.user,
                body=f"{text}\n{request.build_absolute_uri(post.get_absolute_url())}".strip(),
            )
            Share.objects.create(
                post=post, user=request.user, channel="message", conversation=conversation
            )
            if is_ajax:
                return JsonResponse(
                    {
                        "ok": True,
                        "mode": "message",
                        "message": "Publication partagée dans la discussion.",
                        "shares_count": post.shares_count,
                        "redirect": reverse("conversation", args=[conversation.pk]),
                    }
                )
            flash.success(request, "Publication partagée dans la discussion.")
            return redirect("conversation", pk=conversation.pk)

    repost = Post.objects.create(
        author=request.user,
        shared_from=post,
        body=text,
        audience="public",
    )
    Share.objects.create(post=post, user=request.user, channel="feed")
    if post.author_id != request.user.pk:
        notify(
            post.author,
            request.user,
            "share",
            f"{request.user.profile.name} a partagé votre publication.",
            repost.get_absolute_url(),
        )
    if is_ajax:
        return JsonResponse(
            {
                "ok": True,
                "mode": "feed",
                "message": "Publication partagée sur votre profil.",
                "shares_count": post.shares_count,
                "redirect": None,
            }
        )
    flash.success(request, "Publication partagée sur votre profil.")
    return redirect("home")


@login_required
def share_targets(request, pk):
    """Discussions du compte, pour le choix « Envoyer dans une discussion »."""
    get_object_or_404(visible_posts_for(request.user), pk=pk)
    conversations = Conversation.objects.filter(participants__user=request.user).distinct().order_by("-id")[:50]
    return JsonResponse(
        {
            "ok": True,
            "conversations": [
                {"id": item.pk, "title": item.title or "Discussion privée"}
                for item in conversations
            ],
        }
    )


@login_required
@require_POST
def toggle_save(request, pk):
    post = get_object_or_404(visible_posts_for(request.user), pk=pk)
    saved, created = SavedPost.objects.get_or_create(post=post, user=request.user)
    if not created:
        saved.delete()
        flash.success(request, "Publication retirée des enregistrements.")
    else:
        flash.success(request, "Publication enregistrée.")
    return _safe_next(request, post.get_absolute_url())


@login_required
def saved_posts(request):
    posts = [item.post for item in SavedPost.objects.filter(user=request.user)]
    return render(
        request, "feed/saved.html", {"posts": _decorate(posts, request.user)}
    )


@login_required
@require_POST
def delete_post(request, pk):
    post = get_object_or_404(Post, pk=pk)
    if post.author != request.user:
        flash.error(request, "Vous ne pouvez supprimer que vos publications.")
        return redirect(post.get_absolute_url())
    post.delete()
    flash.success(request, "Publication supprimée.")
    return redirect("home")


@login_required
def search(request):
    query = request.GET.get("q", "").strip()
    context = {
        "query": query,
        "posts": [],
        "people": [],
        "groups": [],
        "pages": [],
        "events": [],
        "listings": [],
    }
    if query:
        from accounts.models import blocked_user_ids
        from directory.models import Event, Listing, Page

        search_posts = list(
            visible_posts_for(request.user)
            .filter(Q(body__icontains=query) | Q(author__username__icontains=query))
            .prefetch_related(
                "reactions",
                "share_records",
                "comments__author__profile",
                "comments__replies__author__profile",
            )[:20]
        )
        context["posts"] = _decorate(search_posts, request.user)
        context["people"] = (
            User.objects.filter(
                Q(username__icontains=query)
                | Q(profile__display_name__icontains=query)
                | Q(profile__city__icontains=query)
            )
            .exclude(pk__in=blocked_user_ids(request.user))
            .select_related("profile")[:20]
        )
        context["groups"] = Conversation.objects.filter(
            kind="group", title__icontains=query, participants__user=request.user
        ).distinct()[:10]
        context["pages"] = Page.objects.filter(
            Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(city__icontains=query)
        )[:10]
        context["events"] = Event.objects.filter(
            Q(title__icontains=query) | Q(place__icontains=query)
        ).filter(Q(visibility="public") | Q(created_by=request.user))[:10]
        context["listings"] = Listing.objects.filter(status="active").filter(
            Q(title__icontains=query)
            | Q(category__icontains=query)
            | Q(location__icontains=query)
        )[:10]
    return render(request, "feed/search.html", context)

# --- Reels ---
def _visible_reels(user):
    from accounts.models import blocked_user_ids

    queryset = Reel.objects.select_related("author__profile").prefetch_related(
        "likes", "comments__author__profile", "saves", "share_records"
    )
    if getattr(user, "is_authenticated", False):
        queryset = queryset.exclude(author_id__in=blocked_user_ids(user))
    return queryset


def _decorate_reels(reels, user):
    for reel in reels:
        summary = reel.reaction_summary()
        reel.rxn_summary = summary
        reel.rxn_total = sum(summary.values())
        reel.rxn_list = [
            (kind, summary[kind]) for kind in REACTION_ORDER if summary.get(kind)
        ]
        reel.mine = reel.my_reaction_kind(user)
        reel.liked = bool(reel.mine)
        reel.can_delete = getattr(user, "is_authenticated", False) and reel.author_id == user.id
        reel.comment_items = list(reel.comments.all())
        reel.comment_count = len(reel.comment_items)
        reel.share_count = reel.share_records.count()
        reel.saved = (
            ReelSave.objects.filter(reel=reel, user=user).exists()
            if getattr(user, "is_authenticated", False)
            else False
        )
    return reels


def _visible_live_streams(user):
    from accounts.models import blocked_user_ids

    queryset = LiveStream.objects.select_related("host__profile")
    if getattr(user, "is_authenticated", False):
        queryset = queryset.exclude(host_id__in=blocked_user_ids(user))
    return queryset


@login_required
@never_cache
def reels(request):
    items = _decorate_reels(list(_visible_reels(request.user)), request.user)
    return render(request, "feed/reels.html", {"reels": items, "reaction_choices": Reaction._meta.get_field("kind").choices})


@login_required
def reel_create(request):
    form = ReelForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        reel = form.save(commit=False)
        reel.author = request.user
        reel.save()
        flash.success(request, "Reel publié.")
        return redirect("reels")
    return render(request, "feed/reel_form.html", {"form": form})


@login_required
@require_POST
def reel_like(request, pk):
    reel = get_object_or_404(_visible_reels(request.user), pk=pk)
    like, created = ReelLike.objects.get_or_create(reel=reel, user=request.user)
    if not created:
        like.delete()
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True, "likes": reel.likes.count(), "liked": created})
    return redirect("reels")


@login_required
@require_POST
def reel_react(request, pk):
    reel = get_object_or_404(_visible_reels(request.user), pk=pk)
    valid_kinds = dict(Reaction._meta.get_field("kind").choices)
    kind = (request.POST.get("kind") or "like").strip()
    if kind not in valid_kinds:
        kind = "like"
    reaction = ReelLike.objects.filter(reel=reel, user=request.user).first()
    if reaction and reaction.kind == kind:
        reaction.delete()
    elif reaction:
        reaction.kind = kind
        reaction.save(update_fields=["kind"])
    else:
        ReelLike.objects.create(reel=reel, user=request.user, kind=kind)
        if reel.author_id != request.user.id:
            notify(
                reel.author,
                request.user,
                "like",
                f"{request.user.profile.name} a réagi à votre reel.",
                reverse("reels") + f"#reel-{reel.pk}",
            )
    summary = reel.reaction_summary()
    mine = reel.my_reaction_kind(request.user)
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse(
            {
                "ok": True,
                "reactions": sum(summary.values()),
                "summary": summary,
                "mine": mine,
            }
        )
    return redirect(f"{reverse('reels')}#reel-{reel.pk}")


@login_required
@require_POST
def reel_comment(request, pk):
    reel = get_object_or_404(_visible_reels(request.user), pk=pk)
    body = (request.POST.get("body") or "").strip()
    if not body:
        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "error": "Écris un commentaire."}, status=400)
        flash.error(request, "Écris un commentaire.")
        return redirect(f"{reverse('reels')}#reel-{reel.pk}")
    comment = ReelComment.objects.create(reel=reel, author=request.user, body=body[:500])
    if reel.author_id != request.user.pk:
        notify(
            reel.author,
            request.user,
            "comment",
            f"{request.user.profile.name} a commenté votre reel.",
            reverse("reels") + f"#reel-{reel.pk}",
        )
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        profile = getattr(request.user, "profile", None)
        display_name = profile.name if profile else request.user.username
        initials = "".join(part[:1].upper() for part in (display_name or "").split()[:2]) or request.user.username[:1].upper()
        avatar_url = ""
        try:
            if profile and profile.avatar:
                avatar_url = profile.avatar.url
        except Exception:
            avatar_url = ""
        return JsonResponse(
            {
                "ok": True,
                "comment": {
                    "id": comment.pk,
                    "author": display_name,
                    "initial": initials,
                    "avatar": avatar_url,
                    "body": comment.body,
                },
                "count": reel.comments.count(),
            }
        )
    return redirect(f"{reverse('reels')}#reel-{reel.pk}")


@login_required
@require_POST
def reel_save(request, pk):
    reel = get_object_or_404(_visible_reels(request.user), pk=pk)
    saved, created = ReelSave.objects.get_or_create(reel=reel, user=request.user)
    if not created:
        saved.delete()
    return JsonResponse({"ok": True, "saved": created})


@login_required
@require_POST
def reel_share(request, pk):
    reel = get_object_or_404(_visible_reels(request.user), pk=pk)
    ReelShare.objects.create(reel=reel, user=request.user)
    if reel.author_id != request.user.pk:
        notify(
            reel.author,
            request.user,
            "share",
            f"{request.user.profile.name} a partage votre reel.",
            reverse("reels") + f"#reel-{reel.pk}",
        )
    return JsonResponse({"ok": True, "shares": reel.share_records.count()})


@login_required
@require_POST
def reel_delete(request, pk):
    reel = get_object_or_404(Reel, pk=pk)
    if reel.author == request.user:
        reel.delete()
        flash.success(request, "Reel supprimé.")
    return redirect("reels")


# --- Direct ---
@login_required
def live_list(request):
    from accounts.models import blocked_user_ids

    streams = live_streams_now(request.user)
    hidden = blocked_user_ids(request.user)
    replays = list(
        LiveStream.objects.filter(status="ended", clips__isnull=False)
        .exclude(host_id__in=hidden)
        .annotate(clip_count=Count("clips"))
        .select_related("host__profile")
        .order_by("-ended_at")[:12]
    )
    return render(request, "feed/live_list.html", {"streams": streams, "replays": replays})


@login_required
def live_now_fragment(request):
    streams = live_streams_now(request.user)
    html = render_to_string("feed/_live_now.html", {"live_now": streams}, request=request)
    return JsonResponse({"count": len(streams), "html": html})


@login_required
def live_create(request):
    if request.method == "POST":
        title = (request.POST.get("title") or "").strip()[:120] or f"Direct de {request.user.profile.name}"
        stream = LiveStream.objects.create(host=request.user, title=title)
        return redirect("live_host", pk=stream.pk)
    return render(request, "feed/live_create.html")


@login_required
def live_host(request, pk):
    stream = get_object_or_404(LiveStream, pk=pk, host=request.user)
    started_ms = int(stream.started_at.timestamp() * 1000) if stream.started_at else 0
    return render(
        request,
        "feed/live_host.html",
        {"stream": stream, "started_ms": started_ms, "limit_seconds": LIVE_MAX_SECONDS},
    )


@login_required
@require_POST
def live_restart(request, pk):
    """Repart pour une nouvelle periode de 2 h, sans couper le direct ni perdre les spectateurs."""
    stream = get_object_or_404(LiveStream, pk=pk, host=request.user)
    if stream.status == "ended":
        return JsonResponse({"ok": False, "error": "Direct terminé."}, status=400)
    now = timezone.now()
    stream.started_at = now
    stream.save(update_fields=["started_at"])
    return JsonResponse({"ok": True, "pk": stream.pk, "started_at_ms": int(now.timestamp() * 1000)})


@login_required
@require_POST
def live_clip(request, pk):
    stream = get_object_or_404(LiveStream, pk=pk, host=request.user)
    if stream.status == "ended":
        return JsonResponse({"ok": False, "error": "Direct terminé."}, status=400)
    now = timezone.now()
    clip_file = request.FILES.get("clip")
    if not clip_file:
        return JsonResponse({"ok": False, "error": "Segment manquant."}, status=400)
    try:
        validate_upload(clip_file, "video")
    except ValidationError as exc:
        return JsonResponse({"ok": False, "error": " ".join(exc.messages)}, status=400)
    clip = LiveClip.objects.create(stream=stream, video=clip_file)
    if stream.started_at is None:
        stream.started_at = now
    stream.status = "live"
    stream.last_heartbeat = now
    stream.save(update_fields=["status", "last_heartbeat", "started_at"])
    return JsonResponse({"ok": True, "clip_id": clip.pk, "url": clip.video.url})


@login_required
@require_POST
def live_end(request, pk):
    stream = get_object_or_404(LiveStream, pk=pk, host=request.user)
    if stream.status != "ended":
        stream.status = "ended"
        stream.ended_at = timezone.now()
        stream.last_heartbeat = timezone.now()
        stream.save(update_fields=["status", "ended_at", "last_heartbeat"])
    replay = publish_live_replay(stream)
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True, "status": "ended", "post_id": replay.pk if replay else None})
    return redirect("home")


@login_required
def live_watch(request, pk):
    stream = get_object_or_404(_visible_live_streams(request.user), pk=pk)
    now = timezone.now()
    if stream.status == "live" and stream.last_heartbeat < now - timedelta(seconds=35):
        stream.status = "ended"
        stream.ended_at = now
        stream.save(update_fields=["status", "ended_at"])
        publish_live_replay(stream)
    return render(request, "feed/live_watch.html", {"stream": stream})


@login_required
def live_state(request, pk):
    stream = get_object_or_404(_visible_live_streams(request.user), pk=pk)
    now = timezone.now()
    if stream.status == "live" and stream.last_heartbeat < now - timedelta(seconds=35):
        stream.status = "ended"
        stream.ended_at = now
        stream.save(update_fields=["status", "ended_at"])
        publish_live_replay(stream)
    limit_reached = stream.status == "live" and live_limit_reached(stream, now)
    key = (request.GET.get("key") or "")[:64]
    if key and stream.status == "live":
        LiveViewer.objects.update_or_create(stream=stream, key=key, defaults={"last_seen": now})
    viewers = stream.viewers.filter(last_seen__gte=now - timedelta(seconds=12)).count()
    after = 0
    try:
        after = int(request.GET.get("after") or 0)
    except (TypeError, ValueError):
        after = 0
    clips = stream.clips.filter(pk__gt=after).order_by("pk")
    elapsed = int((now - stream.started_at).total_seconds()) if stream.started_at else 0
    return JsonResponse({
        "status": stream.status,
        "viewers": viewers,
        "clips": [{"id": c.pk, "url": c.video.url} for c in clips],
        "title": stream.title,
        "host": stream.host.profile.name,
        "started_at_ms": int(stream.started_at.timestamp() * 1000) if stream.started_at else 0,
        "limit_seconds": LIVE_MAX_SECONDS,
        "remaining": max(0, LIVE_MAX_SECONDS - elapsed),
        "limit_reached": limit_reached,
    })


@login_required
def live_comments(request, pk):
    stream = get_object_or_404(_visible_live_streams(request.user), pk=pk)
    items = stream.comments.select_related("author__profile").order_by("created_at")[:100]
    return JsonResponse({"comments": [{"author": c.author.profile.name, "body": c.body, "time": timezone.localtime(c.created_at).strftime("%H:%M")} for c in items]})


@login_required
@require_POST
def live_comment(request, pk):
    stream = get_object_or_404(_visible_live_streams(request.user), pk=pk)
    body = (request.POST.get("body") or "").strip()[:300]
    if not body:
        return JsonResponse({"ok": False, "error": "Commentaire vide."}, status=400)
    comment = LiveComment.objects.create(stream=stream, author=request.user, body=body)
    return JsonResponse({"ok": True, "comment": {"author": comment.author.profile.name, "body": comment.body, "time": timezone.localtime(comment.created_at).strftime("%H:%M")}})


# --- Souvenirs ---
@login_required
def memories(request):
    now = timezone.localtime()
    base_qs = Post.objects.filter(author=request.user).select_related("author__profile").prefetch_related("reactions", "share_records", "comments__author__profile", "comments__replies__author__profile").order_by("-created_at")
    all_posts = list(base_qs)
    today_posts = [p for p in all_posts if timezone.localtime(p.created_at).month == now.month and timezone.localtime(p.created_at).day == now.day and timezone.localtime(p.created_at).year < now.year]
    cutoff = timezone.now() - timedelta(days=30)
    old_posts = [p for p in all_posts if p.created_at < cutoff][:20]
    _decorate(today_posts, request.user)
    _decorate(old_posts, request.user)
    return render(request, "feed/memories.html", {"today_posts": today_posts, "old_posts": old_posts, "now": now})



# ---------------------------------------------------------------------------
# Programme Créateurs : page publique et suivi dans l'administration
# ---------------------------------------------------------------------------


def _staff_only(request):
    """Réserve une page au seul compte administrateur."""
    if not (request.user.is_staff or request.user.is_superuser):
        raise Http404


def createurs(request):
    """Page publique du Programme Créateurs (consultable sans compte)."""
    from .createurs import classement, lire_reglages, mois_en_francais, montant_lisible

    reglages = lire_reglages()
    lignes = classement(limite=10) if reglages["actif"] else []
    prix = reglages["prix"]
    return render(
        request,
        "feed/createurs.html",
        {
            "actif": reglages["actif"],
            "prix": prix,
            "prix_lisible": {place: montant_lisible(valeur) for place, valeur in prix.items()},
            "classement": lignes,
            "mois": mois_en_francais(),
        },
    )


@login_required
def admin_createurs(request):
    """Administration → Programme Créateurs : classement du mois et réglages."""
    _staff_only(request)

    from .createurs import (
        CLE_PRIX,
        PRIX_DEFAUT,
        classement,
        lire_reglages,
        mois_en_francais,
        montant_lisible,
    )

    if request.method == "POST":
        from accounts.monitoring import setting_set

        setting_set("createurs_actif", "1" if request.POST.get("actif") else "0")
        for place, cle in CLE_PRIX.items():
            brut = str(request.POST.get("prix_%d" % place) or "")
            texte = brut.replace(" ", "").replace("\u202f", "").replace("\u00a0", "").strip()
            try:
                valeur = max(0, int(texte))
            except ValueError:
                valeur = PRIX_DEFAUT[place]
            setting_set(cle, str(valeur))
        flash.success(request, "Réglages du Programme Créateurs enregistrés.")
        return redirect("admin_createurs")

    reglages = lire_reglages()
    tous = classement(limite=0)
    lignes = tous[:20]
    for ligne in lignes:
        ligne["recompense"] = (
            montant_lisible(reglages["prix"].get(ligne["rang"], 0)) if ligne["rang"] <= 3 else ""
        )
    return render(
        request,
        "feed/admin_createurs.html",
        {
            "actif": reglages["actif"],
            "prix": reglages["prix"],
            "classement": lignes,
            "total_membres": len(tous),
            "mois": mois_en_francais(),
        },
    )
