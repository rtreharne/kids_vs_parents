# Kids vs Parents

Django web app game with alternating kid/parent spoken quiz turns, AI question generation, strict safety filtering, and podcast episode automation.

## Features
- Anonymous two-player quiz sessions (kid vs parent)
- Infinite gameplay with non-repeating questions per game
- Buffered question generation using `gpt-4.1-mini`
- Strict moderation + rule-based safety checks
- On-demand podcast generation pipeline with RSS feed output
- Celery + Redis background workers

## Quick Start (Docker)
```bash
docker compose up --build
```

Then open `http://localhost:8002`.

## Environment Variables
See `.env.example`.

## Tests
```bash
docker compose run --rm web python manage.py test
```
