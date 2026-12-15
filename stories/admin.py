from django.contrib import admin

from .models import Story, StoryView


@admin.register(Story)
class StoryAdmin(admin.ModelAdmin):
    list_display = ("author", "kind", "text", "created_at", "expires_at")
    list_filter = ("kind", "audience")


@admin.register(StoryView)
class StoryViewAdmin(admin.ModelAdmin):
    list_display = ("story", "viewer", "created_at")
