from .models import Notification


def notify(recipient, actor, kind, text, url=""):
    """Crée une notification, sauf si le destinataire est l'auteur de l'action."""
    if recipient is None:
        return None
    if actor is not None and recipient.pk == actor.pk:
        return None
    return Notification.objects.create(
        recipient=recipient, actor=actor, kind=kind, text=text, url=url
    )


def notify_many(recipients, actor, kind, text, url=""):
    for recipient in recipients:
        notify(recipient, actor, kind, text, url)
