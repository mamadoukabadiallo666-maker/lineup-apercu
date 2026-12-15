from django.contrib import messages as flash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from chat.models import Conversation, Message
from notifications.services import notify

from .forms import CommentForm, PostForm
from .models import Comment, Post, Reaction, SavedPost, Share
from .services import visible_posts_for


def _pages(queryset, request, size=10):
    return Paginator(queryset, size).get_page(request.GET.get("page"))


def _decorate(posts, user):
    for post in posts:
        post.can_delete = user.is_authenticated and post.author == user
        post.saved = (
            user.is_authenticated and SavedPost.objects.filter(post=post, user=user).exists()
        )
        post.reactions_grouped = post.reaction_summary()
    return posts


def home(request):
    if not request.user.is_authenticated:
        return redirect("login")
    queryset = (
        visible_posts_for(request.user)
        .prefetch_related("reactions", "comments")
        .annotate(nb_comments=Count("comments", distinct=True))
    )
    page = _pages(queryset, request)
    context = {
        "page_obj": page,
        "posts": _decorate(page.object_list, request.user),
        "form": PostForm(),
        "reaction_choices": Reaction._meta.get_field("kind").choices,
    }
    return render(request, "feed/home.html", context)


def explore(request):
    queryset = (
        visible_posts_for(request.user)
        .filter(audience="public")
        .prefetch_related("reactions", "comments")
    )
    query = request.GET.get("q", "").strip()
    if query:
        queryset = queryset.filter(
            Q(body__icontains=query) | Q(author__username__icontains=query)
        )
    page = _pages(queryset, request)
    context = {
        "page_obj": page,
        "posts": _decorate(page.object_list, request.user),
        "query": query,
        "reaction_choices": Reaction._meta.get_field("kind").choices,
    }
    return render(request, "feed/explore.html", context)


@login_required
def post_create(request):
    form = PostForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        post = form.save(commit=False)
        post.author = request.user
        post.save()
        flash.success(request, "Publication envoyée.")
        return redirect("home")
    return render(request, "feed/post_form.html", {"form": form})


def post_detail(request, pk):
    post = get_object_or_404(
        Post.objects.select_related("author", "author__profile", "page").prefetch_related(
            "reactions", "comments__author__profile", "comments__replies"
        ),
        pk=pk,
    )
    if not request.user.is_authenticated and post.audience != "public":
        return redirect("login")

    comments = post.comments.filter(parent__isnull=True).select_related(
        "author", "author__profile"
    ).prefetch_related("replies__author__profile")
    _decorate([post], request.user)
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
    post = get_object_or_404(Post, pk=pk)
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
    return redirect(request.POST.get("next") or post.get_absolute_url())


@login_required
@require_POST
def add_comment(request, pk):
    post = get_object_or_404(Post, pk=pk)
    form = CommentForm(request.POST)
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
    else:
        flash.error(request, "Le commentaire est vide.")
    return redirect(post.get_absolute_url())


@login_required
@require_POST
def share_post(request, pk):
    post = get_object_or_404(Post, pk=pk)
    target = request.POST.get("conversation")
    text = (request.POST.get("text") or "").strip()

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
            flash.success(request, "Publication partagée dans la discussion.")
            return redirect("conversation", pk=conversation.pk)

    Share.objects.create(post=post, user=request.user, channel="feed")
    notify(
        post.author,
        request.user,
        "share",
        f"{request.user.profile.name} a partagé votre publication.",
        post.get_absolute_url(),
    )
    flash.success(request, "Publication partagée sur votre profil.")
    return redirect(post.get_absolute_url())


@login_required
@require_POST
def toggle_save(request, pk):
    post = get_object_or_404(Post, pk=pk)
    saved, created = SavedPost.objects.get_or_create(post=post, user=request.user)
    if not created:
        saved.delete()
        flash.success(request, "Publication retirée des enregistrements.")
    else:
        flash.success(request, "Publication enregistrée.")
    return redirect(request.POST.get("next") or post.get_absolute_url())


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


def search(request):
    query = request.GET.get("q", "").strip()
    context = {"query": query, "posts": [], "people": [], "groups": [], "pages": [], "events": []}
    if query:
        context["posts"] = visible_posts_for(request.user).filter(
            Q(body__icontains=query) | Q(author__username__icontains=query)
        )[:20]
        context["people"] = User.objects.filter(
            Q(username__icontains=query) | Q(profile__display_name__icontains=query)
        ).select_related("profile")[:10]
        context["groups"] = Conversation.objects.filter(
            kind="group", title__icontains=query
        )[:10]
        from directory.models import Event, Page

        context["pages"] = Page.objects.filter(name__icontains=query)[:10]
        context["events"] = Event.objects.filter(title__icontains=query)[:10]
    return render(request, "feed/search.html", context)
