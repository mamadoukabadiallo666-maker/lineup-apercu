from django.http import Http404
from django.shortcuts import get_object_or_404, redirect

from .models import ShortLink


def short_link(request, code):
    link = get_object_or_404(ShortLink, code=code)
    target = link.resolve()
    if target is None:
        raise Http404("Ce lien ne pointe plus vers rien.")
    ShortLink.objects.filter(pk=link.pk).update(clicks=link.clicks + 1)
    return redirect(target.get_absolute_url())
