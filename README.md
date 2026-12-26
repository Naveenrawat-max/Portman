# Portman

Portman gives candidates a public portfolio at `https://<host>/<username>/` that they
can share instead of a resume. v1 covers candidates and portfolios only: sign-up with
email verification, a profile builder (work, projects, education, skills, and more),
open/hidden visibility with blurred hidden cards, expiring share links, resume PDF
export, data export, anonymous view counts, profile reports and admin moderation.
There is no feed, no likes, no comments and no messaging.

Stack: Django 5.2 LTS, server-rendered templates, Tailwind (built CSS is committed),
PostgreSQL in production (SQLite locally), gunicorn + WhiteNoise.
See [docs/architecture.md](docs/architecture.md) for modules, models, URL map and request flow.

## Local setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # or create .env by hand, see "Environment variables"
python manage.py migrate
python manage.py createcachetable
python manage.py createsuperuser
python manage.py runserver
```

Minimal `.env` for development:

```
SECRET_KEY=any-long-random-string
DEBUG=True
```

Without `DEBUG=True` the app forces HTTPS (secure cookies, SSL redirect), which
`runserver` cannot serve. With no `EMAIL_HOST` set, emails (verification, password
reset) are printed to the console.

## Tests

```bash
POSTGRES_URL=sqlite:///test.sqlite3 SECRET_KEY=test python manage.py test portman
```

Tests use SQLite, a local-memory cache and a temporary `MEDIA_ROOT`; they must leave
`git status` clean.

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `SECRET_KEY` | required | Django secret. Also salts visitor hashes. Use a long random value. |
| `DEBUG` | `False` | Never `True` in production. |
| `POSTGRES_URL` | `sqlite:///db.sqlite3` | Database URL (`postgres://user:pass@host:5432/db`). SSL is required for non-SQLite. |
| `ALLOWED_HOSTS` | empty | Extra comma-separated hosts. `localhost`, `127.0.0.1` and the Render host are built in. Exact hosts only, no wildcards. |
| `SITE_URL` | `http://localhost:8000` | Public base URL used in emails and PDF footers, e.g. `https://portman.example.com`. |
| `CSRF_TRUSTED_ORIGINS` | empty | Comma-separated origins with scheme, e.g. `https://portman.example.com`. |
| `BEHIND_PROXY` | `True` | Trust `X-Forwarded-Proto` from the platform proxy (Render). Set `False` if the app terminates TLS itself. |
| `TRUSTED_PROXY_COUNT` | `1` if `BEHIND_PROXY` else `0` | Proxies in front of the app, for the client IP used by rate limits and view counts. |
| `DB_SSL_REQUIRE` | `True` | Require SSL for non-SQLite databases. Set `False` for a local Postgres without SSL. |
| `CONTACT_EMAIL` | empty | Address shown on the privacy and terms pages for data requests. |
| `KEEPALIVE_SELF` | `True` | On Render, the web process keeps itself and the database awake. |
| `CRON_TOKEN` | empty (off) | Secret for `/tasks/keepalive`, at least 20 characters. See "Staying awake on free plans". |
| `SECURE_HSTS_SECONDS` | `31536000` (production) | Lower while first rolling out HTTPS. |
| `EMAIL_HOST` | empty (console backend) | Set to enable SMTP. |
| `EMAIL_PORT` / `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` / `EMAIL_USE_TLS` | 587 / empty / empty / `True` | SMTP settings. |
| `DEFAULT_FROM_EMAIL` | `Portman <no-reply@portman.local>` | Sender address. |
| `NPM_BIN_PATH` | `npm` | Only for `manage.py tailwind ...` in development (for example a Windows `npm.cmd`). |

## Deploying (Render, native Python)

- Build command:

  ```
  pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate --noinput && python manage.py createcachetable && python manage.py sync_media
  ```

  `createcachetable` is required: rate limits and view de-duplication use the shared
  database cache (`portman_cache_table`) so all workers agree. It is idempotent.
- Start command: `gunicorn Portfolio.wsgi:application --workers 2 --threads 4 --timeout 60`
  (two workers fit the free plan's 512 MB, and threads keep one slow request from stalling the site; the rate limits and the
  database cache are shared between workers).
- Set the environment variables above (at least `SECRET_KEY`, `POSTGRES_URL`, `SITE_URL`,
  `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, and `EMAIL_*` for real mail).
- Uploaded pictures need somewhere permanent: use Supabase Storage (below), or attach a
  persistent disk at `media/`. With neither, uploads vanish whenever the service restarts.
- `staticfiles/` is build output (git-ignored); the compiled Tailwind CSS in
  `theme/static/css/dist/styles.css` is committed, so no Node build is needed on the server.
  After changing templates with new Tailwind classes run `npm run build` in `theme/static_src`
  locally and commit the result.

### Pictures in Supabase Storage (free plan)

1. In Supabase open **Storage**, create a bucket named `media` and switch **Public bucket** on.
2. In **Storage** settings, find the S3 connection: copy the **endpoint** and **region**, and create
   an **access key**. The secret is shown once. These keys can change every file, so keep them
   only in the host's environment.
3. Set all five variables (a partial set stops the app at startup):
   `SUPABASE_S3_ENDPOINT`, `SUPABASE_S3_REGION`, `SUPABASE_S3_ACCESS_KEY_ID`,
   `SUPABASE_S3_SECRET_ACCESS_KEY`, `SUPABASE_BUCKET=media`.
4. Keep `&& python manage.py sync_media` at the end of the build command. It copies pictures that
   are still only in `media/` in the repository, under the same names, and skips ones already there.

Visitors load pictures straight from Supabase and count against its 5 GB cached and 5 GB uncached
egress a month. Uploads are scaled down (profile photos 800 px, project images 1280 px) and browsers
keep them for a week. Without these variables the app uses the local `media/` folder.

### Verify the client IP header on Render (`TRUSTED_PROXY_COUNT`)

Rate limits and view counts key on the client IP. The app takes the Nth entry from the
**end** of `X-Forwarded-For`, where N is `TRUSTED_PROXY_COUNT` (default 1 behind a proxy).
The right N depends on how many proxies the platform puts in front of the app, and Render's
setup has been reported to differ, so check it once on the deployed service instead of guessing:

1. Temporarily log the raw header, for example add
   `logger.warning('XFF=%r REMOTE_ADDR=%r', request.META.get('HTTP_X_FORWARDED_FOR'), request.META.get('REMOTE_ADDR'))`
   at the top of `client_ip()` in `portman/services/ratelimit.py`.
2. Open the site from a device whose public IP you know, optionally sending your own
   `X-Forwarded-For: 1.2.3.4` header with curl to see whether the platform appends to it.
3. Read the Render log. Count entries from the right: the position of your real IP gives
   `TRUSTED_PROXY_COUNT` (last entry is yours means 1; second from last means 2, and so on).
   Never use the first entry: clients can put anything there.
4. Set `TRUSTED_PROXY_COUNT` in the Render environment, remove the log line and redeploy.

If the header has fewer entries than the setting, or an entry is not an IP address, the
code falls back to `REMOTE_ADDR` or to one shared bucket with a higher limit, so a wrong
value degrades to coarse limits rather than an error.

### Scheduled jobs (daily)

| Command | Why |
|---|---|
| `python manage.py purge_view_hashes` | Deletes visitor hashes older than 24 hours. Daily totals are kept. Without it the table only grows (counts stay correct). |
| `python manage.py clearsessions` | Removes expired database sessions. |
| `python manage.py purge_cache` | Deletes expired rows from `portman_cache_table`. The database cache only drops a row when its exact key is read again, so rate-limit entries would otherwise stay long after they expire. |

You do not need to schedule these yourself: `/tasks/keepalive` (below) runs all three, at most once
every 20 hours.

### Staying awake on free plans

A free Render web service sleeps after 15 minutes without a visit, and a free Supabase project
pauses after about a week without database activity. Two tiny URLs deal with both:

- `/healthz` answers `ok` without touching the database, sessions or storage.
- `/tasks/keepalive` reads one row from the database and runs the cleanups above. It answers 404
  without the token and 503 if the database or a cleanup fails.

**On Render this happens by itself.** While the web service runs, one worker requests its own public
`/healthz` every 10 minutes and does the database task every 8 hours. Nothing to set up; switch it off
with `KEEPALIVE_SELF=false`. It does not run in tests or local development. The Render log shows
`Keep-alive timer started` after a deploy. The ping uses no Supabase egress; the database task uses about
1 MB a month.

**It cannot wake a sleeping service.** If Render restarts or suspends the service and it does not come
back up, or it falls asleep anyway, nothing inside it runs until somebody visits.

Optional outside timers, if that matters:

- [cron-job.org](https://cron-job.org): `GET https://YOUR-APP/healthz` every 10 minutes. For the database
  task also set `CRON_TOKEN` (`python -c "import secrets; print(secrets.token_urlsafe(32))"`) and call
  `https://YOUR-APP/tasks/keepalive` with the header `Authorization: Bearer YOUR_CRON_TOKEN`.
- The `keepalive` GitHub workflow runs `scripts/keepalive.py` every 6 hours once the repository variable
  `SITE_URL` (and secret `CRON_TOKEN`) are set.

Keep any outside job pointed at those two URLs only. Pinging a page, image or file makes the server read
from Supabase every time and can use up the free egress quota.

Limits to know:

- Supabase does not guarantee that automated requests stop it pausing a free project.
- Render gives 750 free instance hours per workspace per month: enough for one always-on service only.
- GitHub schedules can be delayed, and are disabled after 60 days without repository activity.

### Link previews (no cron job)

The web process refreshes pending and stale previews (older than 14 days, 20 per run) and purges ones no
profile has linked for a day. It starts this in the background after a request, at most once an hour.

**Do not run `refresh_link_previews` as a separate Render cron job.** With local storage, preview images are files on
the web service's disk, which a cron job cannot reach. The command remains for manual use.

**Outbound HTTP:** the server itself fetches the pages candidates link to (link previews). Requests
go only to public addresses on ports 80/443 (never to this site), are made in the background (never while
a visitor waits for a page), and carry no user data. The host must allow outbound HTTP/HTTPS; if it does
not, cards simply stay on the hostname-and-URL fallback. Each user can add 40 new preview URLs an hour.
Set `LINK_PREVIEW_BACKGROUND=false` to turn off all automatic fetching, or `LINK_PREVIEW_MAINTENANCE=false`
for only the hourly job.

Rate-limit counters hold only a keyed hash of the client address (IPv6 clients are counted
per /64) and are updated under a row lock, so several gunicorn workers share exact counts.

### First deploy of this version: back up first

Migrations 0018 to 0028 drop the old `appwrite_user_id` column and the Endorsement table,
make usernames required and add a unique index on `UPPER(email)`. Take a `pg_dump` before
deploying and expect a short maintenance window: the previous release still selects the
dropped column until the new one is live, so its profile pages fail in between. If two
accounts share an email address (ignoring case), migration 0028 stops with the number of
affected addresses (never the addresses themselves); merge or delete the duplicates in the
admin and run `migrate` again.

### Security notes

- Share-link keys are stored as plain text (the dashboard shows each link again), so a database
  dump can open Hidden profiles: keep backups private and encrypted.

- Sessions are stored in the database (14 days, dropped when the browser closes), so a
  password change or `Session.objects.all().delete()` signs users out everywhere.
- Headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: same-origin`, `Cross-Origin-Opener-Policy: same-origin`, HSTS for one year.
- Check with
  `DEBUG=False SECRET_KEY=<strong> POSTGRES_URL=... python manage.py check --deploy`.
  The only remaining warnings are deliberate: `security.W005`
  (`SECURE_HSTS_INCLUDE_SUBDOMAINS`) and `security.W021` (`SECURE_HSTS_PRELOAD`). Both are
  off because the app may live on a shared `*.onrender.com` domain and they are hard to undo.
  Enable them only on your own domain once every subdomain is HTTPS-only.
  A test (`portman/tests/test_deploy_settings.py`) fails if any other warning appears.
- `check --deploy` also runs two Portman checks and errors (`portman.E001`, `portman.E002`)
  when `DEBUG` is off and `SITE_URL` still points at localhost or no SMTP `EMAIL_HOST` is
  configured. Without them verification links point at localhost and emails only go to
  the logs. Run `check --deploy` in the build or release step to fail fast.
- The rate-limit cache (`portman_cache_table`) is capped at 100000 entries so culling
  does not drop live counters; windows keep their original expiry however often a client retries.

## Before launch

- **Review the privacy and terms pages (`templates/privacy.html`, `templates/terms.html`) with a lawyer before launch.**
  They are plain-language drafts for a personal, non-commercial platform and are not legal advice.
  Set `CONTACT_EMAIL` so they show a working address.
- Rotate every credential that ever appeared in git history (`SECRET_KEY`, database password,
  API keys) before deploying.
- After changing templates or Python files that contain Tailwind classes, rebuild the CSS:
  `cd theme/static_src && npm install && npm run build` and commit `theme/static/css/dist/styles.css`.

## Backups

- Take a `pg_dump` of the database daily (for example `pg_dump -Fc "$POSTGRES_URL" > portman-$(date +%F).dump`),
  keep 7 days, and copy the dumps off the host.
- Back up pictures too (the Supabase bucket, or the `media/` disk).
- Test a restore regularly: `createdb restore_test && pg_restore -d restore_test portman-YYYY-MM-DD.dump`,
  then point a local `POSTGRES_URL` at it and open the app. An untested backup is not a backup.

## Known limitations, planned for v2

- PDF export uses built-in Latin fonts only. Names in CJK, Cyrillic, Arabic and similar
  scripts render as boxes. Bundle a Unicode TTF font.
- Without Supabase Storage, media lives on the local disk and is served by the app; move to object storage
  (S3 compatible) with signed or CDN URLs.
- Media file names are random but public: anyone who knows a URL can fetch the file, also
  for hidden profiles. Use private storage with expiring URLs.
- No two-factor authentication.
- Limits such as active share links, images per project and custom links are checked in
  application code and can be exceeded by simultaneous requests (race conditions). Enforce
  them in the database or with row locks.
- Rate limits are per client IP through the database cache; they are best-effort.
- Admin moderation actions are not audit-logged beyond Django admin's own history, and
  owners are not emailed when their profile is hidden or suspended.
- Share keys travel in the query string, so they can appear in access logs and browser
  history. They are no-referrer and no-store, but treat them as bearer secrets.
- Recruiter and company features are planned for v3.

## License

See [LICENSE](LICENSE).
