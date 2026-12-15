from django.contrib import admin

from .models import Comment, Post, Reaction, SavedPost, Share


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
