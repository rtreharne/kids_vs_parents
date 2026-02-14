from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from web.views import admin_create_episode

urlpatterns = [
    path("admin/podcast/episodes", admin_create_episode, name="admin-podcast-episodes"),
    path("admin/", admin.site.urls),
    path("", include("web.urls")),
    path("podcast/", include("podcast.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
