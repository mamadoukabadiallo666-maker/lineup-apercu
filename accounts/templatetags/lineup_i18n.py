"""Balise de traduction des libellés d'interface LineUp."""
from django import template

from accounts.i18n import DEFAULT_LANGUAGE, translate

register = template.Library()


@register.simple_tag(takes_context=True)
def tr(context, key):
    code = context.get("ui_language", DEFAULT_LANGUAGE)
    return translate(code, key)
