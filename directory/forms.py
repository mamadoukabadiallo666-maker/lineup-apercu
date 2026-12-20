from django import forms

from config.uploads import validate_upload

from .models import Event, Listing, Page


class PageForm(forms.ModelForm):
    class Meta:
        model = Page
        fields = ("name", "category", "description", "avatar", "cover", "website", "phone", "city")

    def clean_avatar(self):
        return validate_upload(self.cleaned_data.get("avatar"), "image")

    def clean_cover(self):
        return validate_upload(self.cleaned_data.get("cover"), "image")


class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = ("title", "description", "place", "starts_at", "ends_at", "cover", "visibility")
        widgets = {
            "starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "ends_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in ("starts_at", "ends_at"):
            self.fields[field].input_formats = ["%Y-%m-%dT%H:%M"]

    def clean_cover(self):
        return validate_upload(self.cleaned_data.get("cover"), "image")


class ListingForm(forms.ModelForm):
    class Meta:
        model = Listing
        fields = ("title", "description", "price", "currency", "category", "location", "image")

    def clean_image(self):
        return validate_upload(self.cleaned_data.get("image"), "image")
