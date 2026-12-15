from django import template

from links.services import link_for

register = template.Library()


@register.simple_tag
def short_url(obj):
    link = link_for(obj)
    if link is None:
        return obj.get_absolute_url() if hasattr(obj, "get_absolute_url") else ""
    return link.get_absolute_url()
