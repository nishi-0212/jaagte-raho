# <img src="jaagte/static/logo.svg" width="40" alt=""> Jaagte Raho

![Python](https://img.shields.io/badge/Python-blue?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-FF4438?logo=redis&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
[![Live](https://img.shields.io/badge/Live-Render-46E3B7?logo=render&logoColor=white)](https://jaagte-raho-ml4r.onrender.com/)

A night watchman for websites. It checks a list of sites on a schedule, keeps a history, and tells a
**small blip** from a **real outage**. It only raises an alert for the second.

*जागते रहो ("stay awake") is the night watchman's call.*

👉  **[Try the Live App](https://jaagte-raho-ml4r.onrender.com/)** (free hosting: the first visit can take about a minute to wake it)

---

## ✨ Features

- checks many sites at once with **async Python**, each with its own interval and timeout
- calls a site down only after **several failed checks in a row**, and back up only after several good ones
- raises **one alert when an outage starts and one when it ends**, on the page and in the log, or by Telegram or email
- runs two workers side by side [without sending the same alert twice](docs/no-duplicate-alerts.md)
- keeps **30 days of history**, with uptime for the last 7 and 30 days
- has an **admin screen** to add, edit, switch off and delete sites
- lets anyone **watch their own sites from the home page**, with no sign-up and a list only they can see
- draws every site as **a house on a lane**, walked at night by Jaggu and Raghu, who stand for the two workers. By day they sleep and Moti the dog takes over
- explains itself on **How it works**, with two small experiments, and in **Night shift**, a small game that teaches the same rule
- has a night and a day theme, and optional sound
- lets visitors **break a demo site** and watch how the watchman reacts

---

## 📸 Screenshots

![Home page](docs/home.png)

When the demo site goes down, the sky turns red until it is back:

![Home page during an outage](docs/home-outage.png)

![Night shift, the game](docs/game.png)

![A visitor causing an outage](docs/demo.png)

![Admin screen](docs/admin.png)

*The sites and history shown are made up.*

---

## 🧠 How It Works

```
Redis (who is due?) → 2 workers → check the website → Postgres (result + decision + alert) → send alert
                                                               ↓
                                                 web pages and admin screen
```

1. **Claim**: a worker claims the sites that are due from Redis, so two workers do not check the same one
2. **Check**: one request with one overall deadline; healthy means a 2xx answer in time
3. **Decide**: 3 failures in a row mean down, 2 good checks in a row mean back up (both adjustable)
4. **Record**: the result, the outage and its alert are saved in one database transaction
5. **Alert**: a worker claims each waiting alert, sends it, and retries if sending fails

Postgres holds the truth and Redis can be lost: the schedule is rebuilt within 30 seconds. The reasoning,
and the rare crash that can still repeat an alert, is in
[How two workers avoid sending the same alert twice](docs/no-duplicate-alerts.md).

### Letting strangers add sites safely

- Every connection for a visitor's site is checked **at the moment of connecting**: only public addresses on
  ports 80 and 443, so redirects and names that change later cannot reach a private network
- A visitor is a random cookie, and the database stores only its hash
- 5 sites each, 200 in total, a limit on adds per hour, and lists are deleted 7 days after the last visit
- A visitor's outage shows on their page and never alerts the owner

---

## 📁 Project Structure

```
jaagte/
  decide.py            blip or outage? A pure function, no I/O
  checker.py           one HTTP check with one overall deadline
  queue.py             whose turn is it? Claims in Redis (Lua)
  store.py             records a result and any alert it causes, in one transaction
  alerts.py            sends waiting alerts, with retries
  worker.py            runs the loops and shuts down cleanly
  api.py, status.py    admin API and public page
  visitors.py          lets anyone watch a few sites, with limits
  guard.py             keeps those sites away from private networks
  demo.py              lets visitors break a demo site and tells what happened
  fakesite.py          the website that fails on purpose
  solo.py              web pages and two workers in one process, for free hosting
  migrations/          SQL, applied at startup
  templates/, static/  the pages (no build step)
tests/                 test suite, run against real Postgres and Redis
docs/                  design notes and free hosting steps
```

---

## 🚀 Run Locally

You need Docker. Copy the settings file and fill in `POSTGRES_PASSWORD` and `ADMIN_TOKEN`
(make each with `openssl rand -hex 24`):

```bash
cp .env.example .env                 # Windows: copy .env.example .env
docker compose up --build -d
```

- Home page: http://localhost:8000
- Other pages: `/how` and `/play`
- Admin screen: http://localhost:8000/admin (sign in with your admin token)

### Watch it catch an outage

```bash
docker compose --profile demo up -d
```

In the admin screen, add `http://fakesite:9000`, then set it to check every 10 seconds under **Edit > Fine-tune**.

```bash
curl localhost:9000/_script/error,error    # a blip: two failures, no alert
curl localhost:9000/_mode/error            # an outage: one alert after about 30 seconds
curl localhost:9000/_mode/ok               # back up: one more alert
docker compose logs -f worker              # follow along
```

---

## 🔌 API

Interactive docs are at `/docs`. Routes marked 🔒 need `Authorization: Bearer <ADMIN_TOKEN>`.

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/status` | the public sites and their uptime, as JSON |
| GET 🔒 | `/api/sites` | list sites |
| POST 🔒 | `/api/sites` | add a site |
| PATCH 🔒 | `/api/sites/{id}` | edit, switch off or switch on |
| DELETE 🔒 | `/api/sites/{id}` | delete a site and its history |
| GET 🔒 | `/api/sites/{id}/checks` | recent checks |
| GET 🔒 | `/api/alerts` | recent alerts and whether they were sent |
| GET | `/healthz`, `/healthz/workers` | is the web process up, and is a worker awake |

---

## ⚙️ Configuration

| Variable | Default | Meaning |
|---|---|---|
| `POSTGRES_PASSWORD` | — | Database password for Docker Compose (required) |
| `ADMIN_TOKEN` | — | Signs you in to the admin screen, at least 16 characters (required) |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | — | Alerts by Telegram (optional) |
| `SMTP_HOST`, `ALERT_EMAIL_FROM`, `ALERT_EMAIL_TO` | — | Alerts by email (optional); see `.env.example` for the rest |
| `VISITOR_SITES` | `false` | Let anyone watch a few sites from the home page |
| `DEMO` | `false` | Let visitors break a demo site from the home page. Only with `python -m jaagte.solo`, as on Render |
| `DOMAIN` | — | Your domain, for the `https` profile |

---

## ✅ Testing

The tests need a real Postgres and Redis, because the locking is what is being tested.

```bash
docker run -d -p 5432:5432 -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=jaagte_test postgres:17-alpine
docker run -d -p 6379:6379 redis:7-alpine
uv run pytest
```

The tests cover:
- blips, outages and recoveries, including hundreds of random histories
- 20 workers recording the same failure at once, which counts once
- two real worker processes and a website that fails on purpose: one alert each way
- a worker killed and Redis wiped in the middle of an outage
- visitor lists staying private, and private network addresses being refused
- the admin API, the public page and the visitor demo

---

## ☁️ Deployment

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/nishi-0212/jaagte-raho)

**Free, on Render and Neon:** `render.yaml` describes the services (Docker, free plan). Paste a Neon
connection string as `DATABASE_URL` when asked. Full steps and limits: [docs/free-hosting.md](docs/free-hosting.md).

**Always on, on your own server:** set `DOMAIN` in `.env`, then run
`docker compose --profile https up --build -d`. Caddy gets the certificate.

---

## ⚠️ Limitations

- It watches from one place. If its own network fails, every site looks down.
- On free hosting it sleeps when nobody visits, and checks nothing while asleep.
- Uptime is the share of checks that passed, so a blip lowers it slightly even though it raises no alert.
- Some sites turn away automated visitors, which looks the same as being down.
- Whoever holds the admin token can make the workers request any address they can reach. Do not share it.

---

## 🔧 Tech Stack

### 🧩 Languages
![Python](https://img.shields.io/badge/Python-blue?logo=python&logoColor=white)
![JavaScript](https://img.shields.io/badge/JavaScript-F7DF1E?logo=javascript&logoColor=white)

### ⚙️ Backend
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Uvicorn](https://img.shields.io/badge/Uvicorn-499848)
![Pydantic](https://img.shields.io/badge/Pydantic-E92063?logo=pydantic&logoColor=white)
![HTTPX](https://img.shields.io/badge/HTTPX-lightgrey)

### 🎨 Frontend
![Jinja](https://img.shields.io/badge/Jinja-7E0C1B?logo=jinja&logoColor=white)

### 📊 Data & Storage
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-FF4438?logo=redis&logoColor=white)

### 🧰 Tools & Deployment
![Pytest](https://img.shields.io/badge/Pytest-0A9EDC?logo=pytest&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)
![Render](https://img.shields.io/badge/Render-46E3B7?logo=render&logoColor=white)

Typeface: [Anek](https://github.com/EkType/Anek) by Ek Type, under the [Open Font License](jaagte/static/OFL.txt).
