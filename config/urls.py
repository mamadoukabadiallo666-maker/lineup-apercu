from django.conf import settings
from django.views.static import serve
from django.contrib import admin
from django.urls import include, path, re_path

from config.db_storage import db_media
from config.views import health, privacy

urlpatterns = [
    path("admin/", admin.site.urls),
    path("sante/", health, name="health"),
    path("confidentialite/", privacy, name="privacy"),
    path("", include("feed.urls")),
    path("", include("accounts.urls")),
    path("", include("chat.urls")),
    path("", include("stories.urls")),
    path("", include("links.urls")),
    path("", include("notifications.urls")),
    path("", include("directory.urls")),
]

urlpatterns += [
    re_path(r"^media/(?P<path>.*)$", db_media, name="db_media"),
]
