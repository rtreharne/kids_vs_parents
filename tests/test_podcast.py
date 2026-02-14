from django.test import TestCase

from podcast.models import PodcastEpisode
from podcast.services import build_rss_xml, generate_episode


class PodcastTests(TestCase):
    def test_generate_episode(self):
        episode = generate_episode(title_hint="Family Quiz Hour", duration_target_min=20)
        self.assertEqual(episode.status, "published")
        self.assertTrue(episode.audio_path.endswith(".mp3"))

    def test_rss_contains_episode(self):
        episode = generate_episode(title_hint="Quiz Feed Test", duration_target_min=20)
        self.assertEqual(PodcastEpisode.objects.filter(id=episode.id).count(), 1)
        xml = build_rss_xml()
        self.assertIn("<rss", xml)
        self.assertIn("Quiz Feed Test", xml)
