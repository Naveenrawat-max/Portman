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
| `SECURE_HSTS_SECONDS` | `31536000` (production) | Lower while first rolling out HTTPS. |
| `EMAIL_HOST` | empty (console backend) | Set to enable SMTP. |
| `EMAIL_PORT` / `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` / `EMAIL_USE_TLS` | 587 / empty / empty / `True` | SMTP settings. |
| `DEFAULT_FROM_EMAIL` | `Portman <no-reply@portman.local>` | Sender address. |
| `NPM_BIN_PATH` | `npm` | Only for `manage.py tailwind ...` in development (for example a Windows `npm.cmd`). |

## Deploying (Render, native Python)

- Build command:

  ```
  pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate --noinput && python manage.py createcachetable
  ```

  `createcachetable` is required: rate limits and view de-duplication use the shared
  database cache (`portman_cache_table`) so all workers agree. It is idempotent.
- Start command: `gunicorn Portfolio.wsgi:application`
- Set the environment variables above (at least `SECRET_KEY`, `POSTGRES_URL`, `SITE_URL`,
  `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, and `EMAIL_*` for real mail).
- Attach a persistent disk and mount it at the `media/` directory (uploads are written there
  and served by the app at `/media/`). Without a disk, uploads vanish on every deploy.
- `staticfiles/` is build output (git-ignored); the compiled Tailwind CSS in
  `theme/static/css/dist/styles.css` is committed, so no Node build is needed on the server.
  After changing templates with new Tailwind classes run `python manage.py tailwind build`
  locally and commit the result.

### Scheduled jobs (daily)

| Command | Why |
|---|---|
| `python manage.py purge_view_hashes` | Deletes visitor hashes older than 24 hours. Daily totals are kept. Without it the table only grows (counts stay correct). |
| `python manage.py clearsessions` | Removes expired database sessions. |

On Render add two cron jobs with the same build and env as the web service.

### Security notes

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

## Backups

- Take a `pg_dump` of the database daily (for example `pg_dump -Fc "$POSTGRES_URL" > portman-$(date +%F).dump`),
  keep 7 days, and copy the dumps off the host.
- Back up the `media/` disk the same way (daily snapshot or `rsync`).
- Test a restore regularly: `createdb restore_test && pg_restore -d restore_test portman-YYYY-MM-DD.dump`,
  then point a local `POSTGRES_URL` at it and open the app. An untested backup is not a backup.

## Known limitations, planned for v2

- PDF export uses built-in Latin fonts only. Names in CJK, Cyrillic, Arabic and similar
  scripts render as boxes. Bundle a Unicode TTF font.
- Uploaded media lives on the local disk and is served by the app. Move to object storage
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
