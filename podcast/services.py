from __future__ import annotations

import datetime as dt
import os
import re
import uuid
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, tostring

from django.conf import settings
from django.utils import timezone

from podcast.models import PodcastEpisode, PodcastSegment


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _default_episode_title() -> str:
    return f"Kids vs Parents Quiz Show {timezone.now().strftime('%Y-%m-%d')}"


def _build_script(title: str, duration_target_min: int) -> list[tuple[str, str]]:
    intro = [
        ("kid-host", f"Welcome to {title}! I'm your kid host."),
        ("parent-host", "And I'm your parent host. Let's play smart and have fun."),
    ]
    rounds = []
    for i in range(max(duration_target_min // 2, 8)):
        rounds.extend(
            [
                ("kid-host", f"Round {i + 1}. Here's a fun general knowledge question for kids."),
                ("parent-host", f"And now a parent challenge in round {i + 1}. Think carefully."),
            ]
        )
    outro = [
        ("kid-host", "Thanks for playing Kids vs Parents with us today."),
        ("parent-host", "See you in the next episode. Keep learning together."),
    ]
    return intro + rounds + outro


def _synthesize_segment_audio(path: Path, text: str) -> int:
    # Placeholder TTS implementation for MVP: store plain text as a .txt sidecar.
    # Replace with real audio synthesis integration in production.
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    # Approximate duration: 150 words per minute.
    word_count = max(len(text.split()), 1)
    duration_ms = int((word_count / 150.0) * 60_000)
    return duration_ms


def _assemble_episode_file(episode_dir: Path, segments: list[PodcastSegment], episode_slug: str) -> tuple[str, int]:
    output_path = episode_dir / f"{episode_slug}.mp3"
    lines = []
    total_ms = 0
    for segment in segments:
        total_ms += segment.duration_ms
        lines.append(f"[{segment.speaker_role}] {segment.text}")
    # Placeholder assembly writes synthetic transcript content to .mp3 path.
    output_path.write_text("\n".join(lines), encoding="utf-8")
    return str(output_path), total_ms // 1000


def generate_episode(title_hint: str | None = None, duration_target_min: int = 20) -> PodcastEpisode:
    title = title_hint or _default_episode_title()
    episode = PodcastEpisode.objects.create(
        title=title,
        rss_guid=str(uuid.uuid4()),
        status="running",
    )

    try:
        script_segments = _build_script(title, duration_target_min)
        episode.script_text = "\n".join([f"{speaker}: {text}" for speaker, text in script_segments])
        episode.save(update_fields=["script_text"])

        episode_slug = _slugify(f"{title}-{episode.id}")
        episode_dir = Path(settings.PODCAST_STORAGE_DIR) / episode_slug
        created_segments = []

        for idx, (speaker, text) in enumerate(script_segments, start=1):
            segment_rel = os.path.join("podcast", episode_slug, f"segment-{idx}.txt")
            segment_abs = Path(settings.MEDIA_ROOT) / segment_rel
            duration_ms = _synthesize_segment_audio(segment_abs, text)
            created = PodcastSegment.objects.create(
                episode=episode,
                sequence=idx,
                speaker_role=speaker,
                text=text,
                audio_path=segment_rel,
                duration_ms=duration_ms,
            )
            created_segments.append(created)

        audio_abs = Path(settings.MEDIA_ROOT) / "podcast" / episode_slug / f"{episode_slug}.mp3"
        audio_path, duration_sec = _assemble_episode_file(audio_abs.parent, created_segments, episode_slug)

        rel_audio = str(Path(audio_path).relative_to(settings.MEDIA_ROOT))
        episode.audio_path = rel_audio
        episode.duration_sec = duration_sec
        episode.status = "published"
        episode.published_at = timezone.now()
        episode.save(update_fields=["audio_path", "duration_sec", "status", "published_at"])
        return episode
    except Exception as exc:
        episode.status = "failed"
        episode.error_message = str(exc)
        episode.save(update_fields=["status", "error_message"])
        raise


def episode_to_dict(episode: PodcastEpisode) -> dict:
    audio_url = f"{settings.BASE_URL}{settings.MEDIA_URL}{episode.audio_path}" if episode.audio_path else ""
    rss_item_url = f"{settings.BASE_URL}/podcast/episodes/{episode.id}"
    return {
        "id": str(episode.id),
        "status": episode.status,
        "audio_url": audio_url,
        "rss_item_url": rss_item_url,
        "duration_sec": episode.duration_sec,
    }


def build_rss_xml() -> str:
    rss = Element("rss", version="2.0")
    channel = SubElement(rss, "channel")
    SubElement(channel, "title").text = "Kids vs Parents Podcast"
    SubElement(channel, "link").text = settings.BASE_URL
    SubElement(channel, "description").text = "Family quiz game podcast episodes"
    SubElement(channel, "lastBuildDate").text = dt.datetime.utcnow().strftime("%a, %d %b %Y %H:%M:%S GMT")

    episodes = PodcastEpisode.objects.filter(status="published").order_by("-published_at")[:100]
    for episode in episodes:
        item = SubElement(channel, "item")
        SubElement(item, "guid").text = episode.rss_guid
        SubElement(item, "title").text = episode.title
        SubElement(item, "description").text = episode.title
        pub = episode.published_at or timezone.now()
        SubElement(item, "pubDate").text = pub.strftime("%a, %d %b %Y %H:%M:%S GMT")
        audio_url = f"{settings.BASE_URL}{settings.MEDIA_URL}{episode.audio_path}"
        enclosure = SubElement(item, "enclosure")
        enclosure.set("url", audio_url)
        enclosure.set("type", "audio/mpeg")
        enclosure.set("length", str(max(episode.duration_sec, 1)))

    return tostring(rss, encoding="unicode")
