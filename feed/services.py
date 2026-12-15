from django.db.models import Q

from accounts.models import Follow
from .models import Post


def friend_ids_for(user):
    if not user.is_authenticated:
        return []
    following = Follow.objects.filter(follower=user).values_list("following_id", flat=True)
    return list(
        Follow.objects.filter(follower_id__in=following, following=user).values_list(
            "follower_id", flat=True
        )
    )


def visible_posts_for(user):
    queryset = Post.objects.select_related("author", "author__profile", "page")
    if not user.is_authenticated:
        return queryset.filter(audience="public").order_by("-created_at")
    return queryset.filter(
        Q(audience="public") | Q(author=user) | Q(audience="friends", author_id__in=friend_ids_for(user))
    ).order_by("-created_at")
