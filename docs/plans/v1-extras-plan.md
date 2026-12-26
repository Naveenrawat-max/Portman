# Portman v1 extras plan

Chosen by the owner (26 Dec): GitHub import, named private links with open tracking, project stories, tailored links, skills with proof. Plus a languages section and an optional resume photo (off by default).

## Global constraints
- Same as docs/plans/v1-plan.md: TDD, Python venv /home/user/venv, tests `POSTGRES_URL=sqlite:///test.sqlite3 SECRET_KEY=test /home/user/venv/bin/python manage.py test portman`.
- Candidates never see viewer identities: only whether and when a link was opened. No raw IPs stored.
- Never show account email or phone on public pages. No feed or social features.
- Keep the existing visual style; the owner refines design later.
- Never fetch third-party pages during a page view. Outgoing requests carry no user data.
- Commits: configured git identity, no Claude author, no Co-Authored-By, no Claude mentions. Do not push.
- Ownership: every mutating view is login_required, POST only, and other users' objects give 404.
- Item caps and text length caps as for existing sections; new text fields capped at 3000 characters.

## Data model (one migration, built first)
- `ShareLink.label` CharField(80, blank).
- `ShareLink.projects` M2M to Project, blank (empty means all projects).
- `ShareLink.open_count` PositiveIntegerField default 0, `first_opened_at`, `last_opened_at` nullable.
- `ShareLinkOpen(link FK cascade, opened_at, visitor_hash, day)`, unique (link, visitor_hash, day); hashes purged after 24h like view hashes.
- `Project.problem`, `Project.approach`, `Project.outcome` (TextField blank, max 3000), `Project.video_url` (URLField blank).
- `Skill.projects` M2M to Project, blank.
- `Project.github_repo_id` BigIntegerField null (dedupe imports); unique per profile when set.
- `Language(profile FK, name 60, level choices basic/conversational/fluent/native, position)`; cap 20.
- `Profile.pdf_include_photo` is NOT stored: the photo toggle is an export option, off by default.

## Features
- F1 GitHub import: dashboard page takes a GitHub username (prefilled from profile.github), lists public non-fork repos from api.github.com (unauthenticated; optional GITHUB_TOKEN env), user ticks repos, projects are created with title, description, tools (languages/topics), repository URL, homepage as live URL, start date from created_at. Re-import skips existing github_repo_id. Fixed host only, timeout, size cap, rate limit 10/hour, clear errors for unknown user and rate limit.
- F2 Named private links: label on create and edit; a valid keyed view records one open per visitor per day (bots, owner, previews, HEAD excluded); share page shows label, open count, first and last opened. Keyed links work and are tracked for Open profiles too.
- F3 Project stories: problem, approach, outcome and demo video on the project form; public page shows them; YouTube (youtube-nocookie), Vimeo and Loom URLs embed, other URLs show as a link card.
- F4 Tailored links: choose projects per link; a visitor with that key sees only those projects (and skill proof limited to them). Say on the share page that Open profiles show everything to anyone who removes the key.
- F5 Skills with proof: pick projects on the skill form; on the public page a skill with projects is clickable and shows/jumps to those projects.
- F6 Languages: a section like the others (dashboard, public page, PDF, JSON export, completeness unchanged).
- F7 Resume photo: export option "Include my photo", off by default, for Modern and Classic header/sidebar; local media file only via the existing safe link_callback.
