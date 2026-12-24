from django import forms

from config.uploads import PHOTO_ACCEPT, validate_upload

from .models import Comment, Post, Reel


class PostForm(forms.ModelForm):
    poll_question = forms.CharField(
        required=False,
        max_length=200,
        label="Question du sondage",
        widget=forms.TextInput(
            attrs={"placeholder": "Posez votre question", "maxlength": 200}
        ),
    )
    poll_options = forms.CharField(
        required=False,
        label="Réponses",
        widget=forms.Textarea(
            attrs={
                "rows": 3,
                "placeholder": "Une réponse par ligne (2 à 4 réponses)",
            }
        ),
    )

    class Meta:
        model = Post
        fields = ("body", "image", "video", "audio", "audience")
        widgets = {
            "body": forms.Textarea(
                attrs={"rows": 4, "maxlength": 2000, "placeholder": "Quoi de neuf ?"}
            ),
            "image": forms.ClearableFileInput(attrs={"accept": PHOTO_ACCEPT}),
            "video": forms.ClearableFileInput(attrs={"accept": "video/*"}),
        }
        labels = {
            "body": "",
            "image": "Photo",
            "video": "Vidéo",
            "audio": "Note vocale",
            "audience": "Visible par",
        }

    def clean_image(self):
        return validate_upload(self.cleaned_data.get("image"), "image")

    def clean_video(self):
        return validate_upload(self.cleaned_data.get("video"), "video")

    def clean_audio(self):
        return validate_upload(self.cleaned_data.get("audio"), "audio")

    def poll_options_list(self):
        raw = getattr(self, "cleaned_data", {}).get("poll_options") or ""
        options = [line.strip() for line in raw.splitlines() if line.strip()]
        return options[:4]

    def clean(self):
        cleaned = super().clean()
        question = (cleaned.get("poll_question") or "").strip()
        options = self.poll_options_list()
        if question and len(options) < 2:
            raise forms.ValidationError(
                "Un sondage a besoin d'une question et de deux réponses au moins."
            )
        if options and not question:
            raise forms.ValidationError("Écrivez la question du sondage.")
        if not any(
            cleaned.get(field) for field in ("body", "image", "video", "audio")
        ) and not (question and len(options) >= 2):
            raise forms.ValidationError(
                "Écrivez un message ou ajoutez une photo, une vidéo ou une note vocale."
            )
        return cleaned


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ("body",)
        widgets = {
            "body": forms.TextInput(attrs={"placeholder": "Votre commentaire…", "maxlength": 500})
        }
        labels = {"body": ""}


class ReelForm(forms.ModelForm):
    class Meta:
        model = Reel
        fields = ("video", "caption")
        widgets = {
            "video": forms.FileInput(attrs={"accept": "video/*"}),
            "caption": forms.TextInput(attrs={"maxlength": 300, "placeholder": "Écrivez une légende…"}),
        }
        labels = {"video": "Vidéo du reel", "caption": "Légende"}
        help_texts = {"video": "Format vertical conseillé, jusqu'à 3 minutes (120 Mo maximum)."}

    def clean_video(self):
        return validate_upload(self.cleaned_data.get("video"), "video")
