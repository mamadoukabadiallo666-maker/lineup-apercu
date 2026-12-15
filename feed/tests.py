from django.test import TestCase
from django.urls import reverse

from accounts.models import Follow, Profile
from chat.models import Conversation, Message, Participant
from feed.models import Post, Reaction
from links.models import ShortLink


class BaseSetUp(TestCase):
    def setUp(self):
        from django.contrib.auth.models import User

        self.alice = User.objects.create_user("alice", password="test12345")
        self.bob = User.objects.create_user("bob", password="test12345")
        self.bob_post = Post.objects.create(author=self.bob, body="Bonjour LineUp")


class FeedTests(BaseSetUp):
    def test_profile_created(self):
        self.assertTrue(Profile.objects.filter(user=self.alice).exists())

    def test_home_requires_login(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 302)

    def test_private_audience_hidden(self):
        Post.objects.create(author=self.bob, body="Secret", audience="private")
        self.client.login(username="alice", password="test12345")
        response = self.client.get(reverse("explore"))
        self.assertNotContains(response, "Secret")

    def test_reaction_toggle(self):
        self.client.login(username="alice", password="test12345")
        url = reverse("react", args=[self.bob_post.pk])
        self.client.post(url, {"kind": "love"})
        self.assertEqual(self.bob_post.reactions.count(), 1)
        self.client.post(url, {"kind": "love"})
        self.assertEqual(self.bob_post.reactions.count(), 0)

    def test_short_link_redirects(self):
        link = ShortLink.objects.create(target_type="post", target_id=self.bob_post.pk)
        response = self.client.get(link.get_absolute_url())
        self.assertRedirects(response, self.bob_post.get_absolute_url())

    def test_follow(self):
        self.client.login(username="alice", password="test12345")
        self.client.post(reverse("toggle_follow", args=["bob"]))
        self.assertTrue(Follow.objects.filter(follower=self.alice, following=self.bob).exists())


class ChatTests(BaseSetUp):
    def setUp(self):
        super().setUp()
        self.conversation = Conversation.objects.create(kind="private", created_by=self.alice)
        Participant.objects.create(conversation=self.conversation, user=self.alice, role="admin")
        Participant.objects.create(conversation=self.conversation, user=self.bob, role="member")
        self.client.login(username="alice", password="test12345")

    def test_send_message(self):
        self.client.post(
            reverse("send_message", args=[self.conversation.pk]), {"body": "Salut"}
        )
        self.assertEqual(self.conversation.messages.count(), 1)

    def test_non_member_cannot_read(self):
        from django.contrib.auth.models import User

        outsider = User.objects.create_user("outsider", password="test12345")
        self.client.login(username="outsider", password="test12345")
        response = self.client.get(reverse("conversation", args=[self.conversation.pk]))
        self.assertEqual(response.status_code, 404)

    def test_start_private_is_idempotent(self):
        self.client.get(reverse("start_private", args=["bob"]))
        self.client.get(reverse("start_private", args=["bob"]))
        self.assertEqual(Conversation.objects.filter(kind="private").count(), 1)
