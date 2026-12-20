from django.contrib import admin

from .models import Comment, LiveClip, LiveComment, LiveStream, Post, Reaction, Reel, ReelLike, SavedPost, Share


class CommentInline(admin.TabularInline):
    model = Comment
    extra = 0


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("author", "body", "audience", "page", "created_at")
    list_filter = ("audience", "created_at")
    search_fields = ("body", "author__username")
    inlines = [CommentInline]


@admin.register(Reaction)
class ReactionAdmin(admin.ModelAdmin):
    list_display = ("post", "user", "kind", "created_at")
    list_filter = ("kind",)


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("author", "post", "body", "created_at")
    search_fields = ("body", "author__username")


@admin.register(Share)
class ShareAdmin(admin.ModelAdmin):
    list_display = ("post", "user", "channel", "created_at")


@admin.register(SavedPost)
class SavedPostAdmin(admin.ModelAdmin):
    list_display = ("post", "user", "created_at")


@admin.register(Reel)
class ReelAdmin(admin.ModelAdmin):
    list_display = ("author", "caption", "created_at")
    search_fields = ("caption", "author__username")


@admin.register(ReelLike)
class ReelLikeAdmin(admin.ModelAdmin):
    list_display = ("reel", "user", "created_at")


@admin.register(LiveStream)
class LiveStreamAdmin(admin.ModelAdmin):
    list_display = ("host", "title", "status", "created_at", "last_heartbeat")
    list_filter = ("status",)
    search_fields = ("title", "host__username")


@admin.register(LiveClip)
class LiveClipAdmin(admin.ModelAdmin):
    list_display = ("stream", "created_at")


@admin.register(LiveComment)
class LiveCommentAdmin(admin.ModelAdmin):
    list_display = ("stream", "author", "body", "created_at")
    search_fields = ("body", "author__username")
