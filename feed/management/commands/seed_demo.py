"""Crée un jeu de données de démonstration.

Usage : python manage.py seed_demo
"""
import os

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta

from accounts.models import Follow, Friendship
from chat.models import Conversation, Message, Participant
from directory.models import Event, EventAttendee, Listing, Page, PageFollow
from feed.models import Comment, Post, Reaction
from stories.models import Story

USERS = [
    ("amina", "Amina Diallo", "Designer produit à Conakry."),
    ("moussa", "Moussa Camara", "Développeur Django, café et football."),
    ("fatou", "Fatou Barry", "Photographe. Je raconte la ville en images."),
]

POSTS = [
    ("amina", "Premier jour sur LineUp. Hâte de voir ce que vous publiez.", "public"),
    ("moussa", "Astuce Django : select_related et prefetch_related évitent des dizaines de requêtes.", "public"),
    ("fatou", "Lumière du matin sur le port, avant que la ville ne se réveille.", "friends"),
    ("amina", "Une bonne interface ne se remarque pas : elle fonctionne, simplement.", "public"),
]


class Command(BaseCommand):
    help = "Crée des comptes, discussions et contenus de démonstration."

    def handle(self, *args, **options):
        if os.environ.get("LINEUP_SEED_DEMO", "") != "1":
            self.stdout.write("Données de démonstration ignorées (LINEUP_SEED_DEMO=1 requis).")
            return
        users = {}
        for username, name, bio in USERS:
            user, created = User.objects.get_or_create(
                username=username, defaults={"email": f"{username}@example.com"}
            )
            if created:
                user.set_password("lineup2026")
                user.save()
            user.profile.display_name = name
            user.profile.bio = bio
            user.profile.city = "Conakry"
            user.profile.save()
            users[username] = user

        amina, moussa, fatou = users["amina"], users["moussa"], users["fatou"]

        for a, b in ((amina, moussa), (fatou, amina), (fatou, moussa)):
            link, created = Friendship.objects.get_or_create(
                requester=a, addressee=b
            )
            if link.status != Friendship.ACCEPTED:
                link.accept()

        for a, b in ((amina, moussa), (moussa, amina), (fatou, amina), (amina, fatou)):
            Follow.objects.get_or_create(follower=a, following=b)

        posts = []
        for username, body, audience in POSTS:
            post, _ = Post.objects.get_or_create(
                author=users[username], body=body, defaults={"audience": audience}
            )
            posts.append(post)

        for post in posts:
            for user in (amina, moussa, fatou):
                if user != post.author:
                    Reaction.objects.get_or_create(post=post, user=user, defaults={"kind": "like"})

        Comment.objects.get_or_create(
            post=posts[0], author=moussa, defaults={"body": "Bienvenue Amina !"}
        )
        Comment.objects.get_or_create(
            post=posts[1], author=fatou, defaults={"body": "Je garde l'astuce, merci."}
        )

        private, _ = Conversation.objects.get_or_create(
            kind="private", created_by=amina, defaults={}
        )
        Participant.objects.get_or_create(conversation=private, user=amina, defaults={"role": "admin"})
        Participant.objects.get_or_create(conversation=private, user=moussa, defaults={"role": "member"})
        if not private.messages.exists():
            Message.objects.create(conversation=private, author=amina, body="Salut Moussa, tu as vu le nouveau fil ?")
            Message.objects.create(conversation=private, author=moussa, body="Oui, l'interface est très proche de WhatsApp.")
            Message.objects.create(conversation=private, author=amina, body="On teste le partage de publication ?")

        group, _ = Conversation.objects.get_or_create(
            kind="group", title="Quartier Nord", defaults={"created_by": amina}
        )
        for user in (amina, moussa, fatou):
            Participant.objects.get_or_create(
                conversation=group,
                user=user,
                defaults={"role": "admin" if user == amina else "member"},
            )
        if not group.messages.exists():
            Message.objects.create(conversation=group, author=moussa, body="Réunion du quartier samedi à 10 h.")
            Message.objects.create(conversation=group, author=fatou, body="Je serai là.")

        Story.objects.get_or_create(
            author=fatou,
            text="Lever de soleil sur le port.",
            defaults={
                "kind": "text",
                "background": "#1f6f5c",
                "expires_at": timezone.now() + timedelta(hours=20),
            },
        )

        page, _ = Page.objects.get_or_create(
            name="Boulangerie Sow",
            defaults={
                "owner": moussa,
                "category": "business",
                "description": "Pain chaud tous les matins, quartier Almamya.",
                "city": "Conakry",
                "phone": "+224 620 00 00 00",
            },
        )
        PageFollow.objects.get_or_create(page=page, user=amina)

        event, _ = Event.objects.get_or_create(
            title="Fête du port",
            defaults={
                "description": "Musique, restauration et rencontres.",
                "place": "Port de Conakry",
                "starts_at": timezone.now() + timedelta(days=7),
                "created_by": amina,
            },
        )
        EventAttendee.objects.get_or_create(event=event, user=amina, defaults={"status": "going"})

        Listing.objects.get_or_create(
            title="Vélo de ville",
            defaults={
                "description": "Très bon état, révisé.",
                "price": 850000,
                "currency": "GNF",
                "category": "vélo",
                "location": "Conakry",
                "seller": fatou,
            },
        )

        self.stdout.write(self.style.SUCCESS(
            "Démo prête : amina, moussa, fatou — mot de passe « lineup2026 »."
        ))
