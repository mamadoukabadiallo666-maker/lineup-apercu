from django import forms

from config.uploads import validate_upload

from .models import Conversation


class GroupForm(forms.Form):
    title = forms.CharField(label="Nom du groupe", max_length=80)
    members = forms.CharField(
        label="Membres",
        required=False,
        help_text="Noms d'utilisateur séparés par des virgules.",
        widget=forms.TextInput(attrs={"placeholder": "amina, moussa, fatou"}),
    )
    avatar = forms.FileField(label="Photo du groupe", required=False)
    description = forms.CharField(
        label="Description",
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Decrivez le groupe en quelques mots"}),
    )

    def clean_avatar(self):
        return validate_upload(self.cleaned_data.get("avatar"), "image")

    def clean_members(self):
        raw = self.cleaned_data.get("members", "")
        return [name.strip().lstrip("@") for name in raw.split(",") if name.strip()]
