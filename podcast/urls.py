from django.urls import path

from podcast import views

urlpatterns = [
    path("rss.xml", views.rss_feed, name="podcast-rss"),
]
