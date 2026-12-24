# Jaagte raho

*जागते रहो, "stay awake": the night watchman's call.*

A night watchman for websites. It checks a list of sites on a schedule, keeps a history,
and tells a small blip from a real outage. It only wakes you for the second.

- Checks many sites at once with async Python
- A site is down only after several failed checks in a row (3 by default), and back only
  after several good ones (2 by default)
- One alert when an outage starts and one when it ends, by Telegram, email or both
- A public status page with uptime for the last 7 and 30 days
- Two workers by default, [without duplicate alerts](docs/no-duplicate-alerts.md)

![Status page](docs/status-page.png)

![A visitor causing an outage](docs/demo.png)

![Admin screen](docs/admin.png)

*Screenshots use made-up sites and history.*

## Run it

You need Docker. Copy the settings file, then fill in `POSTGRES_PASSWORD` and
`ADMIN_TOKEN`:

```bash
cp .env.example .env
```

```bash
docker compose up --build -d
```

The status page is at <http://localhost:8000>. Add your sites at
<http://localhost:8000/admin>, signing in with your admin token: type an address and press
**Watch**. You can also edit, switch off and delete sites there, and see which alerts were sent. Or use the API (its forms are at
`/docs`):

```bash
curl -X POST localhost:8000/api/sites \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" \
  -d '{"name": "My demo", "url": "https://example.com", "interval_seconds": 60, "timeout_seconds": 10}'
```

With no Telegram or email settings, alerts are written to the worker's log.

**Telegram:** create a bot with [@BotFather](https://t.me/BotFather) and send it a
message. Then open `https://api.telegram.org/bot<token>/getUpdates` to find your chat ID.

## Watch it catch an outage

Start the website that fails on purpose:

```bash
docker compose --profile demo up -d
```

Add it as a site with the URL `http://fakesite:9000/` and an interval of 10 seconds.
Then cause a blip (two failures, no alert):

```bash
curl localhost:9000/_script/error,error
```

And a real outage (one alert after about 30 seconds):

```bash
curl localhost:9000/_mode/error
```

Bring it back with `/_mode/ok`. `slow` and `drop` are the other ways it can fail.
Follow along with `docker compose logs -f worker`.

## Put it online

**Free, for a portfolio:** [docs/free-hosting.md](docs/free-hosting.md) uses Render and Neon.
It sleeps when nobody is visiting. The page also gets a "Break something" section, where
visitors can cause a blip or an outage and watch the watchman react.

**Always on, on your own server:**

On a server with Docker, point a domain at it, set `DOMAIN` in `.env`, and run:

```bash
docker compose --profile https up --build -d
```

Caddy gets the certificate. Host it somewhere other than the sites it watches, or it
will go down with them. Then have any outside monitor watch `/healthz/workers`, which
returns 503 when no worker is awake: someone has to watch the watchman.

## How it works

```
             due times                  results, incidents, alerts
  Redis  <------------->  worker x2  <----------------------------->  Postgres
                            |    |                                       |
                      checks sites  sends alerts               api: status page, admin
```

| File | Job |
|---|---|
| `decide.py` | Blip or outage? Pure function, no I/O |
| `checker.py` | One HTTP check with one overall deadline |
| `queue.py` | Whose turn is it? Claims in Redis |
| `store.py` | Records a result and any alert it causes, in one transaction |
| `alerts.py` | Sends waiting alerts, with retries |
| `worker.py` | Runs the loops and shuts down cleanly |
| `api.py`, `status.py` | Admin API, admin screen and public page |
| `templates/`, `static/` | The two pages. No build step, nothing loaded from other servers |
| `demo.py` | Lets visitors break a demo site and tells what happened (`DEMO=true`) |
| `solo.py` | Web pages and two workers in one process, for free hosting |
| `fakesite.py` | The website that fails on purpose |

Some choices worth knowing:

- **Postgres holds the truth; Redis can be lost.** The schedule is rebuilt from Postgres
  within 30 seconds. While Redis is unreachable no checks run, and the page says "Not
  checked recently" instead of claiming all is well.
- **Uptime is the share of checks that passed**, by UTC day. Blips lower it slightly even
  though they send no alert. It is rounded down, so 100% means every check passed. Time
  when the watchman itself was off counts neither way.
- **An outage starts at its first failed check**, not when the third one confirmed it.
- **Healthy means a 2xx answer**, after redirects, within the timeout. Page content is not
  checked.
- **Site addresses are public** on the status page, without their query strings.

## Limits

- It watches from one place. If its own network fails, every site looks down.
- The admin token is all-powerful, and its holder can make the workers request any
  address they can reach, including private ones. Do not share it.
- In rare crashes an alert can arrive twice. [Why](docs/no-duplicate-alerts.md#what-is-not-guaranteed).

## Tests

They need a real Postgres and Redis, because locking is what is being tested. The test
database is wiped on every run.

```bash
docker run -d -p 5432:5432 -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=jaagte_test postgres:17-alpine
```

```bash
docker run -d -p 6379:6379 redis:7-alpine
```

```bash
uv run pytest
```

## Credits

The typeface is [Anek](https://github.com/EkType/Anek) by Ek Type, under the
[Open Font License](jaagte/static/OFL.txt).
