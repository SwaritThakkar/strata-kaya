# Deploying the Strata backend

The backend is the REST API (Ask, the web app's data, evidence media) and the MCP server.
The web app on Vercel (`https://strata-kaya.vercel.app`) talks to the REST API through `VITE_API_URL`.
The blueprint below is what runs on Render (free plan). Any Docker host works the same way.

## What's in the repo

| File | Purpose |
|---|---|
| `Dockerfile` | python 3.12-slim + ffmpeg + uv. Installs from `uv.lock`, copies the code, the demo projects and the committed model-read caches (`.cache/extract`, `.cache/ask`), then runs `strata serve` |
| `.dockerignore` | keeps `.venv`, `web/`, `.git`, local DBs and `.env` out of the image |
| `render.yaml` | Render blueprint (free plan) with two services: `strata-api` (REST + Ask) and `strata-mcp` (MCP over streamable HTTP for Amber) |

## Environment

| Variable | Value in the image / blueprint | Notes |
|---|---|---|
| `GEMINI_API_KEY` | none in the image; set it as a secret in the dashboard | Without it, Strata runs on the committed caches plus the deterministic rule planner. Answers stay grounded but are blunter, and new photos and voice clips can't be read |
| `STRATA_AUTO_REPLAY` | `1` | Replays the demo project's capture manifest the first time a project is opened, so the graph is populated on boot |
| `STRATA_DB_DIR` | `/tmp/strata-db` | Must be writable. On the free plan it is ephemeral and is rebuilt by the auto-replay on every boot, which takes about 1–2 s from the committed caches |
| `STRATA_CORS_ORIGINS` | `https://strata-kaya.vercel.app,http://localhost:5173` | Comma-separated list of allowed browser origins |
| `PORT` | set by the platform (default 8000) | REST API port. In the API container, MCP listens on 8001 internally |

## Run it locally with Docker

```bash
docker build -t strata .
docker run --rm -p 8000:8000 -p 8001:8001 -e GEMINI_API_KEY=... strata
curl localhost:8000/api/health                       # {"ok": true}
curl -F text="where is the chiller" localhost:8000/api/projects/alpha/ask
```

The image was not test-built on the development machine (no Docker available there). The same command,
`uv run strata serve`, runs and is tested locally without Docker.

## Render

1. New → Blueprint → point at this repo. Render reads `render.yaml` and creates `strata-api` and `strata-mcp`.
2. Set `GEMINI_API_KEY` on both services.
3. In Vercel, set `VITE_API_URL=https://<strata-api host>` and redeploy the web app.
4. Point MCP clients (Amber, Claude Desktop) at `https://<strata-mcp host>/mcp`.

Only one port is public per Render web service, which is why MCP runs as its own service. Each service replays the
demo data into its own DB. If you only need the web app, deploy just `strata-api`.

## Limits worth knowing

- `STRATA_AUTO_REPLAY` only ingests captures that are not yet in the DB. A DB built by an older engine version keeps its
  old conclusions, so delete it after engine changes. A fresh `/tmp` DB on every deploy avoids this; locally, remove
  `.cache/db/<project>.db`.

- The free-tier Gemini quota is small. Every model call is cached by content hash, and the rule planner takes over when
  the quota runs out (recorded in each answer's telemetry).
- Ask question media (voice, photos) is stored under `.cache/tmp/ask` inside the container and is lost on redeploy.
  Use a disk mount there too if the citations need to survive.
