from django.http import HttpResponse
from django.views.decorators.http import require_GET

from podcast.services import build_rss_xml


@require_GET
def rss_feed(request):
    content = build_rss_xml()
    return HttpResponse(content, content_type="application/rss+xml")
