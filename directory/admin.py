from django.contrib import admin

from .models import Event, EventAttendee, Listing, Page, PageFollow


@admin.register(Page)
class PageAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "owner", "city", "verified")
    search_fields = ("name", "owner__username")
    list_filter = ("category", "verified")


@admin.register(PageFollow)
class PageFollowAdmin(admin.ModelAdmin):
    list_display = ("page", "user", "created_at")


class EventAttendeeInline(admin.TabularInline):
    model = EventAttendee
    extra = 0


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("title", "place", "starts_at", "visibility", "created_by")
    list_filter = ("visibility",)
    search_fields = ("title", "place")
    inlines = [EventAttendeeInline]


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = ("title", "price", "currency", "category", "seller", "status")
    list_filter = ("status", "category")
    search_fields = ("title", "seller__username")
