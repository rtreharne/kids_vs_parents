from django.contrib import admin

from podcast.models import PodcastEpisode, PodcastSegment

admin.site.register(PodcastEpisode)
admin.site.register(PodcastSegment)
