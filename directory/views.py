from django.contrib import messages as flash
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from notifications.services import notify

from .forms import EventForm, ListingForm, PageForm
from .models import Event, EventAttendee, Listing, Page, PageFollow


@login_required
def page_list(request):
    pages = Page.objects.annotate(nb=Count("followers")).order_by("-nb")
    return render(request, "directory/page_list.html", {"pages": pages})


@login_required
def page_detail(request, pk):
    from feed.models import Comment, Reaction, Share

    page = get_object_or_404(Page.objects.select_related("owner"), pk=pk)
    posts = page.posts.filter(audience="public").select_related("author", "author__profile")
    followers_count = page.followers.count()
    stats = {
        "posts": page.posts.filter(audience="public").count(),
        "followers": followers_count,
        "reactions": Reaction.objects.filter(post__page=page, post__audience="public").count(),
        "comments": Comment.objects.filter(post__page=page, post__audience="public").count(),
        "shares": Share.objects.filter(post__page=page, post__audience="public").count(),
    }
    context = {
        "page": page,
        "posts": posts,
        "followers": followers_count,
        "stats": stats,
        "is_following": request.user.is_authenticated
        and PageFollow.objects.filter(page=page, user=request.user).exists(),
        "is_owner": request.user == page.owner,
    }
    return render(request, "directory/page_detail.html", context)


@login_required
def page_create(request):
    form = PageForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        page = form.save(commit=False)
        page.owner = request.user
        page.save()
        PageFollow.objects.create(page=page, user=request.user)
        flash.success(request, "Page créée.")
        return redirect("page_detail", pk=page.pk)
    return render(request, "directory/page_form.html", {"form": form})


@login_required
def page_edit(request, pk):
    page = get_object_or_404(Page, pk=pk)
    if page.owner != request.user:
        flash.error(request, "Vous ne pouvez modifier que vos propres pages.")
        return redirect("page_detail", pk=page.pk)
    form = PageForm(request.POST or None, request.FILES or None, instance=page)
    if request.method == "POST" and form.is_valid():
        form.save()
        flash.success(request, "Page mise à jour.")
        return redirect("page_detail", pk=page.pk)
    return render(
        request,
        "directory/page_form.html",
        {"form": form, "page": page, "is_edit": True},
    )


@login_required
@require_POST
def toggle_page_follow(request, pk):
    page = get_object_or_404(Page, pk=pk)
    follow, created = PageFollow.objects.get_or_create(page=page, user=request.user)
    if not created:
        follow.delete()
    return redirect("page_detail", pk=page.pk)


@login_required
def event_list(request):
    events = Event.objects.filter(visibility="public").annotate(
        nb=Count("attendees")
    )
    return render(request, "directory/event_list.html", {"events": events})


def _visible_events(user):
    queryset = Event.objects.select_related("created_by")
    if user.is_authenticated:
        return queryset.filter(Q(visibility="public") | Q(created_by=user))
    return queryset.filter(visibility="public")


@login_required
def event_detail(request, pk):
    event = get_object_or_404(_visible_events(request.user), pk=pk)
    attendance = None
    if request.user.is_authenticated:
        attendance = EventAttendee.objects.filter(event=event, user=request.user).first()
    context = {
        "event": event,
        "going": event.attendee_records.filter(status="going").count(),
        "interested": event.attendee_records.filter(status="interested").count(),
        "attendance": attendance,
        "is_organizer": request.user == event.created_by,
    }
    return render(request, "directory/event_detail.html", context)


@login_required
def event_create(request):
    form = EventForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        event = form.save(commit=False)
        event.created_by = request.user
        event.save()
        EventAttendee.objects.create(event=event, user=request.user, status="going")
        flash.success(request, "Événement créé.")
        return redirect("event_detail", pk=event.pk)
    return render(request, "directory/event_form.html", {"form": form})


@login_required
def event_edit(request, pk):
    event = get_object_or_404(Event, pk=pk)
    if event.created_by != request.user:
        flash.error(request, "Vous ne pouvez modifier que vos propres événements.")
        return redirect("event_detail", pk=event.pk)
    form = EventForm(request.POST or None, request.FILES or None, instance=event)
    if request.method == "POST" and form.is_valid():
        form.save()
        flash.success(request, "Événement mis à jour.")
        return redirect("event_detail", pk=event.pk)
    return render(
        request,
        "directory/event_form.html",
        {"form": form, "event": event, "is_edit": True},
    )


@login_required
@require_POST
def rsvp_event(request, pk):
    event = get_object_or_404(_visible_events(request.user), pk=pk)
    status = request.POST.get("status", "going")
    if status not in ("going", "interested", "not_going"):
        status = "going"
    EventAttendee.objects.update_or_create(
        event=event, user=request.user, defaults={"status": status}
    )
    if status == "going":
        notify(
            event.created_by,
            request.user,
            "event",
            f"{request.user.profile.name} participe à « {event.title} ».",
            event.get_absolute_url(),
        )
    return redirect("event_detail", pk=event.pk)


@login_required
def listing_list(request):
    listings = Listing.objects.filter(status="active").select_related("seller", "seller__profile")
    category = request.GET.get("categorie", "").strip()
    if category:
        listings = listings.filter(category__iexact=category)
    return render(
        request,
        "directory/listing_list.html",
        {"listings": listings, "category": category},
    )


@login_required
def listing_detail(request, pk):
    listing = get_object_or_404(
        Listing.objects.select_related("seller", "seller__profile"), pk=pk
    )
    return render(request, "directory/listing_detail.html", {"listing": listing})


@login_required
def listing_create(request):
    form = ListingForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        listing = form.save(commit=False)
        listing.seller = request.user
        listing.save()
        flash.success(request, "Annonce publiée.")
        return redirect("listing_detail", pk=listing.pk)
    return render(request, "directory/listing_form.html", {"form": form})


@login_required
def listing_edit(request, pk):
    listing = get_object_or_404(Listing, pk=pk)
    if listing.seller != request.user:
        flash.error(request, "Vous ne pouvez modifier que vos propres annonces.")
        return redirect("listing_detail", pk=listing.pk)
    form = ListingForm(request.POST or None, request.FILES or None, instance=listing)
    if request.method == "POST" and form.is_valid():
        form.save()
        flash.success(request, "Annonce mise à jour.")
        return redirect("listing_detail", pk=listing.pk)
    return render(
        request,
        "directory/listing_form.html",
        {"form": form, "listing": listing, "is_edit": True},
    )


@login_required
@require_POST
def listing_mark_sold(request, pk):
    listing = get_object_or_404(Listing, pk=pk, seller=request.user)
    listing.status = "sold" if listing.status == "active" else "active"
    listing.save(update_fields=["status"])
    return redirect("listing_detail", pk=listing.pk)
