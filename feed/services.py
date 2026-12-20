from django.db.models import Q

from accounts.models import blocked_user_ids, friend_ids
from .models import Post


def friend_ids_for(user):
    return friend_ids(user)


def visible_posts_for(user):
    queryset = Post.objects.select_related("author", "author__profile", "page")
    if not user.is_authenticated:
        return queryset.filter(audience="public").order_by("-created_at")
    hidden = blocked_user_ids(user)
    return (
        queryset.filter(
            Q(audience="public") | Q(author=user) | Q(audience="friends", author_id__in=friend_ids_for(user))
        )
        .exclude(author_id__in=hidden)
        .order_by("-created_at")
    )
