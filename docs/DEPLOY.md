# Deployment Guide

OnCall AI runs as a single-port web application in production: `start.py` launches the internal demo checkout service (`demo_app.main:app` on `127.0.0.1:8000`) and the public agent API + built React dashboard (`agent.api:app` on `0.0.0.0:$PORT`, default `8001`).

---

## Option 1: Deploy to Render (One-Click Blueprint)

This repository includes [`render.yaml`](../render.yaml) configured for Render's Docker web service on the free plan with `DEMO_MODE=true` and health check `/api/health`.

1. **Push your repository to GitHub** (do not commit `.env` or secret tokens).
2. **Create a new Blueprint in Render**:
   - Open the [Render Dashboard](https://dashboard.render.com/) -> **New +** -> **Blueprint**.
   - Connect your GitHub account and select your `oncall-agent` repository.
   - Render automatically detects `render.yaml` (`runtime: docker`, `healthCheckPath: /api/health`, `DEMO_MODE=true`).
3. **Set secret environment variables** (marked `sync: false` in `render.yaml`):
   - `WEBHOOK_SECRET` *(required for `/api/ingest/*` in `DEMO_MODE=true`; must not be `dev-secret`)*
   - `GEMINI_API_KEY` *(optional; enables Gemini LLM diagnosis & patching instead of offline heuristics)*
   - `OLOSTEP_API_KEY` *(optional; enables live web research citations)*
   - `TELEGRAM_BOT_TOKEN` & `TELEGRAM_CHAT_ID` *(optional; enables 2-way Telegram approval buttons)*
   - `N8N_WEBHOOK_URL` *(optional; enables signed outbound n8n lifecycle webhooks)*
   - `GITHUB_TOKEN` *(optional; ignored when `DEMO_MODE=true` for safety)*
4. **Deploy**:
   - Click **Apply** / **Create Services**. Render builds the multi-stage `Dockerfile` (building `dashboard/dist` with Node 20 and running Python 3.11 + `start.py`).
5. **Verify**:
   - Open your Render URL `https://<your-service>.onrender.com/` to load the dashboard.
   - Check `https://<your-service>.onrender.com/api/health` — it should return `{"status": "ok", "demo_mode": true, ...}` and the sidebar will show the **Demo mode** badge.

---

## Option 2: Deploy with Docker on Any VPS

### Prerequisites
- A Linux VPS (Ubuntu/Debian/etc.) with Docker and Docker Compose v2 installed.
- Ports `8001` (or `80`/`443` via a reverse proxy) open in your firewall.

### Step-by-Step

1. **Clone the repository on your server**:
   ```bash
   git clone <your-repo-url> oncall-agent
   cd oncall-agent
   ```

2. **Create your `.env` file**:
   ```bash
   cp .env.example .env
   ```
   Edit `.env` and set your configuration:
   - Set `DEMO_MODE=true` if exposing the dashboard publicly without auth (enables 30/min write rate limiting, blocks git remote push/PRs, auto-resets every 30 minutes).
   - Set a strong random `WEBHOOK_SECRET` (required in `DEMO_MODE=true`):
     ```bash
     openssl rand -hex 24
     ```
   - Optionally fill `GEMINI_API_KEY`, `OLOSTEP_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `N8N_WEBHOOK_URL` (and `GITHUB_TOKEN` only when `DEMO_MODE=false`).

3. **Build and start the container**:
   ```bash
   docker compose up -d --build
   ```
   This starts the `oncall-agent` service on port `8001` with persistent named volumes for `/app/data`, `/app/audit`, and `/app/incident_reports`.

4. **Verify the deployment**:
   ```bash
   curl http://localhost:8001/api/health
   ```
   Then open `http://<your-vps-ip>:8001` in a browser.

5. **Optional HTTPS Reverse Proxy (Caddy)**:
   Point your domain's DNS `A` record to the VPS and run Caddy:
   ```caddyfile
   oncall.yourdomain.com {
       reverse_proxy localhost:8001
   }
   ```
   Caddy automatically provisions TLS certificates and forwards `/` and `/api/*` to the single container port `8001`.
