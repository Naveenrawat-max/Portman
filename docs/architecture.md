# Portman architecture (v1)

One Django project (`Portfolio/`) with one app (`portman/`), server-rendered templates
and a small amount of Alpine.js. Business rules live in plain modules under
`portman/services/` so they can be tested without HTTP.

## Modules

- `Portfolio/settings.py`: all configuration, secrets only from the environment
  (python-decouple). Database sessions, DatabaseCache, security headers.
  `Portfolio/urls.py`: admin, the media route, then `portman.urls`.
- `portman/models.py`: data model (below). `portman/signals.py` creates a `Profile` for
  every new `User` and deletes uploaded files when rows are deleted.
- `portman/sections.py`: a registry (`SECTIONS`) of the nine list sections (work experience,
  project, education, skill, technology, certification, publication, achievement, link):
  model, form, related name and ordering field. URLs and the generic dashboard views are
  generated from it.
- Views, split by concern:
  - `views_accounts.py`: register, verify email, resend, login, password reset, delete account.
  - `views_dashboard.py`: the builder (dashboard, profile edit, visibility, generic section
    add/edit/delete/move, project images).
  - `views_share.py`: share links. `views_export.py`: PDF export. `views_settings.py`:
    account settings (password, email change, username change) and JSON data export.
  - `views_public.py`: landing page, `robots.txt`, the public profile. `views_reports.py`:
    reporting a profile. `views_admin.py`: staff stats. `views_media.py`: serves `/media/`.
  - `views.py`: contact info (phone) form handler.
- `portman/forms*.py` and `validators.py`: input validation (URLs, years, lengths, usernames).
- `portman/services/`: `accounts`, `verification`, `email_change`, `username_change`,
  `usernames`, `ratelimit`, `images` (re-encode uploads), `blur` (pre-blurred thumbnail),
  `visibility` (who may see what), `sharing`, `sections_public`, `completeness`, `ordering`,
  `pdf`, `export_data`, `views_counter`, `stats`, `moderation`, `link_fetch`, `link_previews`.
- `portman/admin.py`: admin with moderation actions. `management/commands/purge_view_hashes.py`:
  daily cleanup. `management/commands/refresh_link_previews.py`: link-preview refresh and purge.
- `theme/`: Tailwind app (built CSS committed). `templates/`: project-level base, errors,
  auth pages. `portman/templates/`: dashboard, public profile and PDF templates.

## Models

`Profile` (one per user): public `username`, visibility (`hidden` or `open`),
`email_verified`, moderation flags (`locked_by_admin`, suspension), headline, bio, job
preferences, optional salary. Children of `Profile`: `WorkExperience`, `Skill`, `Education`,
`Certification`, `Project` (with `ProjectImage`), `Achievement`, `Publication`,
`ToolTechnology`, `CustomLink`. Sharing and stats: `ShareLink` (random key, expiry),
`ProfileView` (salted visitor hash per day, purged after 24 h), `DailyViewCount`.
Moderation: `Report`, `UsernameRedirect` (old name kept 90 days).
`LinkPreview` is a global cache keyed by the sha256 of a normalised URL (not tied to a profile):
title, description, site name, a locally stored WebP thumbnail and a fetch status.

## Link previews

Every link a candidate adds (project live/repository URL, custom links, website/LinkedIn/GitHub,
credential and publication links) is shown as a preview card on the public profile and with a
status chip on the dashboard.

- Page views never fetch. `public_profile` and `dashboard` only call
  `link_previews.previews_for(urls)`: one query for all URLs on the page. Pending, failed or
  blocked rows render a fallback card (hostname and URL, no image).
- Saving a model with a URL field (signals in `signals.py`) creates a `pending` row inside the
  transaction and, on commit, hands the URL hash to a `ThreadPoolExecutor` (2 workers, at most
  50 queued or running jobs; extra jobs are dropped and stay `pending`). Disabled in tests via
  `LINK_PREVIEW_BACKGROUND`.
- `manage.py refresh_link_previews` (daily) fetches pending rows first, then rows older than
  14 days, up to `--limit` (default 100). A failing URL is retried after 1 h, 6 h, 24 h, then every
  7 days. The same run deletes rows no profile has used for 30 days, and their images.
- The dashboard button POSTs to `/dashboard/link-previews/refresh/` (10 per hour per user) and
  re-queues only the signed-in user's URLs.
- `services/link_fetch.py` is the only code that makes outbound requests for this. It allows
  http/https on ports 80/443 only, no credentials in the URL, resolves the host once and requires every
  answer to be a globally routable address, connects to that validated IP (TLS still verifies the
  hostname), follows at most 3 redirects and validates every hop, caps time (about 6 s), HTML
  (512 KB, stops at `</head>`) and images (2 MB), accepts only HTML and jpeg/png/webp/gif, refuses
  compressed bodies, and sends no cookies or user data (`User-Agent: PortmanLinkPreview/1.0`).
  Images are decoded with Pillow (pixel cap, format allow-list) and re-encoded to a thumbnail up to
  600 px wide under `media/previews/`; third-party images are never hotlinked.

## URL map

| Path | View | Purpose |
|---|---|---|
| `/` | `public.home` | Landing page |
| `/register/`, `/verify/...`, `/login/`, `/logout/`, password reset routes | `views_accounts` | Account lifecycle |
| `/dashboard/` and `/dashboard/<section>/add\|<pk>/edit\|delete\|move/` | `views_dashboard` | Profile builder |
| `/dashboard/visibility/`, `/dashboard/edit-profile/`, `/dashboard/project-image/...` | `views_dashboard` | Visibility, profile, images |
| `/dashboard/share/...` | `views_share` | Share links |
| `/dashboard/export-pdf/`, `/dashboard/export-data/` | `views_export`, `views_settings` | Exports |
| `/dashboard/account/...` | `views_settings` | Password, email, username |
| `/dashboard/delete-account/` | `views_accounts` | Delete account |
| `/admin/`, `/admin/portman-stats/` | Django admin, `views_admin` | Moderation and stats |
| `/media/<path>` | `views_media` | Uploaded files |
| `/privacy/`, `/terms/`, `/robots.txt` | templates | Static pages |
| `/<username>/report/` | `views_reports` | Report a profile |
| `/<username>/` | `public.public_profile` | Public portfolio (must stay last) |

## Request flow

A request passes SecurityMiddleware (HTTPS redirect, HSTS, headers), WhiteNoise (static
files), sessions (database), CSRF, authentication and messages. Account and export POSTs
first call `services/ratelimit`, which counts per client IP (or user) in the shared
database cache; the IP comes from `X-Forwarded-For` using `TRUSTED_PROXY_COUNT`.

For a public profile, `public_profile` resolves the username (old names 301 to the new
one), then asks `services/visibility.decide` for an `Access` object from the profile's
visibility, the viewer (owner, anonymous), a share key and preview mode. Hidden profiles
without a valid key render a blurred card with generic text. Full renders for non-owner,
non-bot GETs call `views_counter.record_view`. `sections_public` builds the section list
and the template renders it with `noindex` and no-referrer headers where needed.

```mermaid
flowchart LR
    Browser --> MW[Security / WhiteNoise / Session / CSRF / Auth]
    MW --> URLS[portman/urls.py]
    URLS -->|/dashboard/...| DASH[views_dashboard, views_share, views_export, views_settings]
    URLS -->|/register /login /verify| ACC[views_accounts]
    URLS -->|/username/| PUB[views_public.public_profile]
    URLS -->|/username/report/| REP[views_reports]
    DASH --> SEC[sections.py registry]
    DASH --> SVC[services: ordering, images, sharing, pdf, export_data, username_change, email_change]
    ACC --> SVC2[services: accounts, verification, ratelimit]
    PUB --> VIS[services.visibility.decide]
    PUB --> SP[services.sections_public]
    PUB --> VC[services.views_counter]
    PUB --> BL[services.blur]
    SVC --> DB[(Models / PostgreSQL)]
    SVC2 --> DB
    VIS --> DB
    SP --> DB
    VC --> DB
    SVC2 --> CACHE[(DatabaseCache)]
    VC --> CACHE
    ADMIN[Django admin + moderation] --> DB
```
