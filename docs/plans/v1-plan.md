# Portman v1 Implementation Plan

**Goal:** Candidates and portfolios only (PRD v1, due 1 Jan 2027). Spec: the approved PRD "Portman product requirements" (requirement IDs A1..M3, P1..P10, U1..U8, R1..R5, V1..V2 are referenced below).

**Architecture:** Keep Django 5.1, server-rendered templates, one app `portman`, existing Tailwind look (no redesign). Tests with Django's test runner on SQLite.

## Global Constraints
- Python venv at `/home/user/venv` (`/home/user/venv/bin/python`). Run tests: `cd /home/user/Portman && POSTGRES_URL=sqlite:///test.sqlite3 SECRET_KEY=test /home/user/venv/bin/python manage.py test portman`.
- TDD: write the failing test first, see it fail, then implement. Every view needs tests for success, auth required, and ownership (another user gets 404).
- Git: commit on branch `v1-build`, small commits. NO Co-Authored-By lines, NO Claude/claude.ai mentions in commits. Never push. Do not add anything from copied skills to the repo.
- No redesign: reuse `templates/base.html` and existing Tailwind classes; new templates match existing look.
- No feed/likes/comments/follower features. Never display account email or phone on public pages.
- Secrets only from env (python-decouple `config`). No hardcoded keys.
- Don't break existing migrations; add new ones.
- Keep functions small; put business rules in plain modules (`portman/services/*.py`, `portman/validators.py`) so they are testable and graphable.

---

### Task 1: Foundation, accounts and email verification
Covers A1-A4, A6, security baseline.
1. Make `Portfolio/settings.py` env-friendly: DB from `POSTGRES_URL` (no `ssl_require` for sqlite URLs), `DEBUG` from env (default False), `SESSION_COOKIE_SECURE`/`CSRF_COOKIE_SECURE`/`SECURE_SSL_REDIRECT` on when not DEBUG and not testing, `EMAIL_BACKEND` console by default and SMTP when `EMAIL_HOST` env set, `DEFAULT_FROM_EMAIL`, `SITE_URL` env. Password validators stay. Remove the junk body of `portman/tests.py`; add `portman/tests/` package.
2. Model changes (new migration): `Profile` gets `username` (unique, lowercase, validated 3-30 chars `[a-z0-9-]`, reserved words blocked: admin, login, logout, register, api, settings, dashboard, static, media, user, users, about, privacy, terms, help, support, portman, www, report), `email_verified` bool, `consent_at` datetime, `visibility` (`hidden` default | `open`), `headline` (120), `years_experience`, `open_to_work`, `preferred_locations`, `remote_preference` (onsite/hybrid/remote/any), `expected_salary` + `salary_currency` + `show_salary` bool default False. Drop `appwrite_user_id`, drop `Endorsement` model, remove appwrite code (`portman/appwrite*.py`, signals referencing it, requirements entries).
3. Sign-up form: name, username, email, password (Django validators), terms/privacy checkbox (records `consent_at`). Email unique (case-insensitive). User inactive until verified; send verification email with a signed token link (django `signing`, 24h expiry) to `/verify/<token>/`; `/verify/resend/` resends (rate-limited). Login refuses unverified users with a clear message.
4. Login, logout (POST), password reset by email (Django views, templates under `templates/registration/`). Rate limit login, sign-up, reset, resend: 5 tries / 5 minutes / IP, using Django cache (existing `rate_limit` helper may be reused).
5. Account deletion `/dashboard/delete-account/`: confirmation page requiring password, deletes user, profile, entries and files (delete uploaded files too).
6. Static `/privacy/` and `/terms/` pages with plain placeholder text.
Tests: username validation incl. reserved words, signup creates inactive user + email sent, verify link works/expired/tampered, login blocked until verified, rate limit, deletion removes files.

### Task 2: Profile builder (dashboard CRUD)
Covers P1-P10 and section rules. Depends on Task 1.
1. Model additions (migration): `Project` gets `role`, `featured` bool, `position`; new `ProjectImage` (up to 6/project); `WorkExperience` gets `employment_type`, `location`, `is_current`; `Education` gets `field_of_study`; `Skill`/`ToolTechnology`/`Certification`/`Publication`/`Achievement` get `position`; new `CustomLink` (label, url, max 5 per profile). Education years stay integers. Add `position` to Work/Education too.
2. Add the missing edit views (projects, education, skills, technologies, certifications, publications/achievements, links) plus add/delete, and reorder (up/down POST) for every list section. Replace the dead commented URL routes. All views `login_required`, POST for mutations, ownership enforced via `get_object_or_404(..., profile=request.user.profile)`.
3. Validation (`portman/validators.py`): end date not before start date; max 3 featured projects; max 6 images; headline 120, bio 1000; years_experience 0-60; salary optional.
4. Image uploads (`portman/services/images.py`): accept JPG/PNG/WebP only, max 5 MB, verify with Pillow, re-encode (strips EXIF/GPS), random filename, applied to profile photo and project images.
5. Completeness meter (`portman/services/completeness.py`): percentage and list of next suggestions (empty sections), shown on the dashboard.
6. Dashboard shows an Open/Hidden switch (publish / unpublish; new profiles start Hidden) and the editing forms; keep existing look.
Tests for each CRUD, ownership, validators, image re-encode (GPS EXIF gone), meter.

### Task 3: Public profile, visibility and sharing
Covers U1-U8 and Privacy. Depends on Task 2.
1. Route `/<username>/` (placed last in urls; reserved words already blocked). Show sections in PRD U2 order, hide empty sections, never email/phone, links shown, salary only if `show_salary`. Old `user/<int>/` route removed or 301 to the new URL.
2. Visibility: Open => full page, no sign-in. Hidden => card with blurred photo, headline, "This profile is hidden". Owner viewing own hidden profile sees full page with a banner.
3. `ShareLink` model (profile, random key via `secrets.token_urlsafe`, `expires_at` nullable = never, `active`). `/<username>/?k=<key>` shows the full profile if valid and unexpired; expired shows hidden card + "This link has expired". Dashboard "Share" flow: choose expiry (24h, 7d, 30d, custom date, never); list active links; change expiry; turn off. Open profiles can also show copy-link.
4. SEO/preview: Open Graph + Twitter tags (title, headline, photo), `noindex` meta and `X-Robots-Tag` for Hidden or key-based views, `robots.txt`, 404/500 templates matching the site.
5. "Preview as visitor" button (renders public view as a visitor, ignoring owner status via `?preview=1` only for the owner).
6. QR code for the profile URL (P1): use a small pure-python generator (`segno`, add to requirements) served as inline SVG.
7. Home page `/` becomes a simple landing page (no directory of profiles in v1).
Tests: every visibility x viewer combination, key valid/expired/disabled/wrong, no PII leakage (assert email/phone strings not in response), noindex headers, N+1 query bound on the profile page (assertNumQueries ceiling).

### Task 4: Resume PDF export
Covers R1-R5. Depends on Task 2.
1. Use `xhtml2pdf` (pure Python, no system libs, deployable on Render native) rendering Django templates to real selectable text. Add to requirements.
2. Three templates under `portman/templates/pdf/`: `classic.html` (one column ATS-friendly), `modern.html` (two columns via table layout with sidebar), `compact.html` (dense). A4 default, US Letter option.
3. Export page `/dashboard/export-pdf/`: pick template, page size, tick sections and individual entries, toggle include email and phone (both off by default). POST returns the PDF as attachment. Footer carries the profile URL.
4. Remove client-side html2pdf.js and old `export_resume_pdf` view.
Tests: each template returns `application/pdf`, extracted text (use `pypdf` in tests, add to requirements-dev or requirements) contains name and entry text, excludes unticked sections, email only when toggled, requires login.

### Task 5: Views, reports, admin, data export
Covers V1-V2, M1-M3, A5, A7. Depends on Task 3.
1. `ProfileView` model (profile, day, visitor hash). Count once per visitor per day using a salted hash of IP+user-agent; never store raw IP; skip owner, bots (UA match), hidden-card renders and previews. Dashboard shows this-week and 30-day counts. Purge hashes older than 24h... (store only the daily hash, delete rows older than 24h for the hash column while keeping counts via a daily counter model `DailyViewCount`).
2. `Report` model + public report form on the profile (reason choice + 300 chars, rate-limited). Django admin: review reports, hide a profile (action sets visibility hidden and locks), suspend account (is_active False), and a simple stats view of sign-ups/verified/published per day. Existing `admin.py` cleaned.
3. Account settings page: change password; change email (re-verify with signed token before switching); change username (old username redirects 301 for 90 days via `UsernameRedirect` model).
4. `/dashboard/export-data/` returns JSON of all the user's data (no password hash).
Tests for counting rules, redirect, report flow, JSON content, email-change verification.

### Task 6: Hardening, docs and final polish
1. Security headers (`SECURE_CONTENT_TYPE_NOSNIFF`, `X_FRAME_OPTIONS=DENY`, HSTS when not DEBUG, referrer policy), `python manage.py check --deploy` clean apart from documented items.
2. `README.md`: setup, env vars, tests, deploy notes for Render (build command runs migrate + collectstatic), backup note.
3. Full suite green; remove dead code and stray files (`templates/Untitled-1.html`, committed `__pycache__` if tracked).
4. `docs/architecture.md` describing modules.
