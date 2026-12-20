from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from config.uploads import validate_upload

from .models import Profile


class SignUpForm(UserCreationForm):
    email = forms.EmailField(label="E-mail")
    display_name = forms.CharField(label="Nom affiché", max_length=60, required=False)

    class Meta:
        model = User
        fields = ("username", "email", "display_name", "password1", "password2")
        labels = {"username": "Nom d'utilisateur"}

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Un compte existe déjà avec cet e-mail.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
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
        widgets = {"bio": forms.Textarea(attrs={"rows": 3, "maxlength": 280})}

    def clean_avatar(self):
        return validate_upload(self.cleaned_data.get("avatar"), "image")

    def clean_cover(self):
        return validate_upload(self.cleaned_data.get("cover"), "image")


class AccountForm(forms.ModelForm):
    username = forms.CharField(label="Nom d'utilisateur", max_length=150)
    first_name = forms.CharField(label="Prénom", max_length=150, required=False)
    last_name = forms.CharField(label="Nom", max_length=150, required=False)
    email = forms.EmailField(label="E-mail", required=False)

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email")

    def clean_username(self):
        value = (self.cleaned_data.get("username") or "").strip()
        if not value:
            raise forms.ValidationError("Le nom d'utilisateur est obligatoire.")
        if User.objects.filter(username__iexact=value).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Ce nom d'utilisateur est déjà pris.")
        return value

    def clean_email(self):
        value = (self.cleaned_data.get("email") or "").strip().lower()
        if value and User.objects.filter(email__iexact=value).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Un compte existe déjà avec cet e-mail.")
        return value
