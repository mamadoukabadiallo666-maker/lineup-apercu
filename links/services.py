from .models import ShortLink

MODEL_TO_TARGET = {
    "profile": "profile",
    "post": "post",
    "conversation": "group",
    "page": "page",
    "event": "event",
    "listing": "listing",
    "story": "story",
}


def link_for(obj):
    """Retourne (ou crée) le lien court d'un objet partageable."""
    if obj is None:
        return None
    target_type = MODEL_TO_TARGET.get(obj._meta.model_name)
    if not target_type:
        return None
    link, _ = ShortLink.objects.get_or_create(
        target_type=target_type, target_id=obj.pk
    )
    return link
