from django.contrib import admin

from .models import Conversation, Message, MessageReaction, Participant


class ParticipantInline(admin.TabularInline):
    model = Participant
    extra = 0


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ("__str__", "kind", "title", "last_message_at")
    list_filter = ("kind",)
    search_fields = ("title",)
    inlines = [ParticipantInline]


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("conversation", "author", "body", "created_at", "pinned")
    search_fields = ("body", "author__username")
    list_filter = ("pinned",)


@admin.register(MessageReaction)
class MessageReactionAdmin(admin.ModelAdmin):
    list_display = ("message", "user", "emoji")
