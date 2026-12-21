from django.contrib import admin

from .models import Block, Follow, Friendship, Profile, Report

admin.site.site_header = "Administration de LineUp"
admin.site.site_title = "LineUp"
admin.site.index_title = "Gestion de LineUp"


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "display_name", "city", "created_at")
    search_fields = ("user__username", "user__email", "display_name")


@admin.register(Follow)
class FollowAdmin(admin.ModelAdmin):
    list_display = ("follower", "following", "created_at")
    search_fields = ("follower__username", "following__username")


@admin.register(Friendship)
class FriendshipAdmin(admin.ModelAdmin):
    list_display = ("requester", "addressee", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("requester__username", "addressee__username")


@admin.register(Block)
class BlockAdmin(admin.ModelAdmin):
    list_display = ("blocker", "blocked", "created_at")
    search_fields = ("blocker__username", "blocked__username")


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("reporter", "target", "reason", "created_at", "treated")
    list_filter = ("reason", "treated")
    search_fields = ("reporter__username", "target__username", "details")
    actions = ["mark_treated"]

    @admin.action(description="Marquer les signalements sélectionnés comme traités")
    def mark_treated(self, request, queryset):
        queryset.update(treated=True)
