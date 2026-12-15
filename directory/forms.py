from django import forms

from .models import Event, Listing, Page


class PageForm(forms.ModelForm):
    class Meta:
        model = Page
        fields = ("name", "category", "description", "avatar", "cover", "website", "phone", "city")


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


class ListingForm(forms.ModelForm):
    class Meta:
        model = Listing
        fields = ("title", "description", "price", "currency", "category", "location", "image")
