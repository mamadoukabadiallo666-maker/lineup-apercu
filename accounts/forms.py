import re

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.forms.models import construct_instance

from config.uploads import PHOTO_ACCEPT, validate_upload

from .models import Profile

NAME_RE = re.compile(r"^[\w @.+\-']+$", re.UNICODE)


def clean_full_name(value):
    return " ".join((value or "").split())


class SpacedUsernameMixin:
    """Le nom peut contenir des espaces ; le validateur Django par défaut les refuse."""

    def _post_clean(self):
        opts = self._meta
        exclude = self._get_validation_exclusions()
        exclude.add("username")
        try:
            self.instance = construct_instance(self, self.instance, opts.fields, opts.exclude)
        except ValidationError as exc:
            self._update_errors(exc)
        try:
            self.instance.full_clean(exclude=exclude, validate_unique=False)
        except ValidationError as exc:
            self._update_errors(exc)
        if self._validate_unique:
            self.validate_unique()


class SignUpForm(SpacedUsernameMixin, UserCreationForm):
    email = forms.EmailField(label="E-mail")
    username = forms.CharField(
        label="Nom",
        max_length=150,
        strip=True,
        help_text="Vous pouvez mettre des espaces, par exemple : Mamadou kaba diallo",
    )
    display_name = forms.CharField(label="Nom affiché (facultatif)", max_length=60, required=False)

    class Meta:
        model = User
        fields = ("username", "email", "display_name", "password1", "password2")

    def clean_username(self):
        value = clean_full_name(self.cleaned_data.get("username"))
        if not value:
            raise forms.ValidationError("Le nom est obligatoire.")
        if len(value) > 150:
            raise forms.ValidationError("Le nom ne peut pas dépasser 150 caractères.")
        if not NAME_RE.fullmatch(value):
            raise forms.ValidationError(
                "Utilisez des lettres, des chiffres, des espaces, un point, un tiret ou une apostrophe."
            )
        if User.objects.filter(username__iexact=value).exists():
            raise forms.ValidationError("Ce nom est déjà utilisé.")
        return value

    def clean_display_name(self):
        return clean_full_name(self.cleaned_data.get("display_name"))

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Un compte existe déjà avec cet e-mail.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = self.cleaned_data["username"]
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
            profile = user.profile
            profile.display_name = self.cleaned_data.get("display_name", "")
            profile.save(update_fields=["display_name"])
        return user


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ("display_name", "bio", "avatar", "cover", "city", "website")
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 3, "maxlength": 280}),
            "avatar": forms.ClearableFileInput(attrs={"accept": PHOTO_ACCEPT}),
            "cover": forms.ClearableFileInput(attrs={"accept": PHOTO_ACCEPT}),
        }

    def clean_avatar(self):
        return validate_upload(self.cleaned_data.get("avatar"), "image")

    def clean_cover(self):
        return validate_upload(self.cleaned_data.get("cover"), "image")


class AccountForm(SpacedUsernameMixin, forms.ModelForm):
    username = forms.CharField(label="Nom d'utilisateur", max_length=150)
    first_name = forms.CharField(label="Prénom", max_length=150, required=False)
    last_name = forms.CharField(label="Nom", max_length=150, required=False)
    email = forms.EmailField(label="E-mail", required=False)

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email")

    def clean_username(self):
        value = clean_full_name(self.cleaned_data.get("username"))
        if not value:
            raise forms.ValidationError("Le nom d'utilisateur est obligatoire.")
        if not NAME_RE.fullmatch(value):
            raise forms.ValidationError(
                "Utilisez des lettres, des chiffres, des espaces, un point, un tiret ou une apostrophe."
            )
        if User.objects.filter(username__iexact=value).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Ce nom d'utilisateur est déjà pris.")
        return value

    def clean_email(self):
        value = (self.cleaned_data.get("email") or "").strip().lower()
        if value and User.objects.filter(email__iexact=value).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Un compte existe déjà avec cet e-mail.")
        return value
