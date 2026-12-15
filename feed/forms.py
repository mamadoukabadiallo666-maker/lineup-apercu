from django import forms

from .models import Comment, Post


class PostForm(forms.ModelForm):
    class Meta:
        model = Post
        fields = ("body", "image", "audience")
        widgets = {
            "body": forms.Textarea(
                attrs={"rows": 4, "maxlength": 2000, "placeholder": "Quoi de neuf ?"}
            )
        }
        labels = {"body": "", "image": "Photo", "audience": "Visible par"}

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("body") and not cleaned.get("image"):
            raise forms.ValidationError("Écrivez un message ou ajoutez une image.")
        return cleaned


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ("body",)
        widgets = {
            "body": forms.TextInput(attrs={"placeholder": "Votre commentaire…", "maxlength": 500})
        }
        labels = {"body": ""}
