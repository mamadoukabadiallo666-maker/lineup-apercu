from django.contrib import admin

from .models import ShortLink


@admin.register(ShortLink)
class ShortLinkAdmin(admin.ModelAdmin):
    list_display = ("code", "target_type", "target_id", "clicks", "created_at")
    search_fields = ("code",)
    list_filter = ("target_type",)
