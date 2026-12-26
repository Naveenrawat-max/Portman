# Graph Report - s  (2026-12-26)

## Corpus Check
- 141 files · ~56,051 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 2 file(s) not represented in the graph (top: .ttf 2)

## Summary
- 2104 nodes · 4670 edges · 141 communities (78 shown, 63 thin omitted)
- Extraction: 96% EXTRACTED · 4% INFERRED · 0% AMBIGUOUS · INFERRED: 167 edges (avg confidence: 0.93)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- .make_user
- models.py
- Profile
- django_db
- views_dashboard.py
- change_username
- views_public.py
- .login
- .project
- .post
- admin.py
- create_link
- fetch_preview
- url
- forms_builder.py
- DashboardHeaderTests
- ExportOptions
- FieldTests
- .visit
- .project
- test_hardening.py
- link_fetch.py
- pdf.py
- .row
- services/link_previews.py
- validators.py
- process_image
- Net
- url_hash
- PinnedBehaviourTests
- signals.py
- LegacyUpgradeTests
- .make
- _HeadParser
- RateLimitedMixin
- hit
- expiry_from_choice
- test_link_fetch.py
- stats.py
- record_view
- BuilderBase
- ProfilePageBase
- _open
- _visitor_today
- make_preview_thumbnail
- make_image
- CustomLink
- ShareLink
- .row
- PdfPhotoTests
- FormCapTests
- blur.py
- Models
- hide_profile
- Queueing
- ReportFormTests
- Certification
- share_create
- normalize_url
- suspend_user
- Import
- .fetch
- Portman
- LimitTests
- TestCase
- ExportTests
- fake_get
- Fetch
- action
- urllib_parse
- ProjectForm
- github_import_view
- hit_identifier
- match_key
- selected_project_ids
- FullProfileLayout
- AdminLoginRateLimitTests
- settings.py
- re
- fetch_repos
- is_bot
- AdminLockRaceTests
- SessionTests
- _Watchdog
- Maintenance
- .setUp
- ProductionConfigCheckTests
- Base
- Parsing
- DatabaseCacheConcurrencyTests
- AdminActionTests
- LoginForm
- Education
- suggest_username
- ShareDashboardTests
- ViewIntegrationTests
- Global Constraints
- WorkExperience
- parse_username
- profile_urls
- AdminUserTests
- ProjectImageTests
- ReorderTests
- LanguageSectionTests
- refresh_link_previews.py
- pdf_extras.py
- delete_account
- HardeningFixTests
- client_ip
- TestCase
- ShareHardeningTests
- LoggingConfigTests
- SoftWrapFilter
- PublicPrivacyTests
- Portman v1 extras plan
- previews_for
- VisibilityTests
- SignalTests
- HiddenPhotoTests
- NoLeakTests
- LoginPerNameLimitTests
- UniqueEmailUserChangeForm
- 0027_suspend_legacy_inactive.py
- secrets
- Section
- summary
- SettingsTests
- SignupNameTests
- FakeRaw
- Command
- read_token
- views_errors.py

## God Nodes (most connected - your core abstractions)
1. `Profile` - 53 edges
2. `create_link()` - 38 edges
3. `Net` - 38 edges
4. `make_image()` - 37 edges
5. `fetch_preview()` - 36 edges
6. `url()` - 35 edges
7. `ShareLink` - 28 edges
8. `Project` - 26 edges
9. `hit()` - 24 edges
10. `FakeResp` - 24 edges

## Surprising Connections (you probably didn't know these)
- `Task 1: Foundation, accounts and email verification` --references--> `Profile`  [INFERRED]
  docs/plans/v1-plan.md → portman/models.py
- `Task 3: Public profile, visibility and sharing` --references--> `ShareLink`  [INFERRED]
  docs/plans/v1-plan.md → portman/models.py
- `Link previews (no cron job)` --references--> `refresh_link_previews()`  [INFERRED]
  README.md → portman/views_dashboard.py
- `Models` --references--> `Profile`  [INFERRED]
  docs/architecture.md → portman/models.py
- `Modules` --references--> `Profile`  [INFERRED]
  docs/architecture.md → portman/models.py

## Import Cycles
- None detected.

## Communities (141 total, 63 thin omitted)

### Community 0 - ".make_user"
Cohesion: 0.05
Nodes (11): delete_account(), _files(), make_token(), AuthTestCase, DeleteAccountTests, LoginTests, PasswordResetTests, signup_data() (+3 more)

### Community 2 - "Profile"
Cohesion: 0.07
Nodes (16): ReportForm, ResendVerificationForm, ExpiryForm, Profile, is_unverified(), get_user_profile(), _held_by_redirect(), is_taken() (+8 more)

### Community 3 - "django_db"
Cohesion: 0.04
Nodes (25): Migration, Migration, Migration, Migration, Migration, Migration, Migration, Migration (+17 more)

### Community 4 - "views_dashboard.py"
Cohesion: 0.06
Nodes (32): Migration, refuse_duplicate_emails(), ProjectImage, Meta, Check, Completeness, compute(), _has_rows() (+24 more)

### Community 5 - "change_username"
Cohesion: 0.06
Nodes (21): AccountPasswordForm, EmailChangeForm, _PasswordConfirmedForm, SignUpForm, UsernameChangeForm, email_in_use(), send_change_email(), change_username() (+13 more)

### Community 6 - "views_public.py"
Cohesion: 0.06
Nodes (25): Link previews, Modules, Portman architecture (v1), Request flow, URL map, Project, Meta, job_preferences() (+17 more)

### Community 7 - ".login"
Cohesion: 0.07
Nodes (13): apply_change(), _fingerprint(), make_token(), _peek_uid(), read_token(), AccessTests, AccountLinkTests, Base (+5 more)

### Community 8 - ".project"
Cohesion: 0.10
Nodes (7): LinkPreviewAdmin, AdminAndDocs, Base, Dashboard, NoFetchOnPageView, PublicCards, RefreshButton

### Community 9 - ".post"
Cohesion: 0.12
Nodes (6): ExportViewTests, LayoutTests, ModernLongResumeTests, PdfBase, text_of(), UnicodeTests

### Community 10 - "admin.py"
Cohesion: 0.09
Nodes (22): AchievementAdmin, CertificationAdmin, CertificationInline, CustomUserAdmin, EducationAdmin, EducationInline, LanguageAdmin, LanguageInline (+14 more)

### Community 11 - "create_link"
Cohesion: 0.13
Nodes (3): create_link(), KeyTests, ShareDashboardTests

### Community 12 - "fetch_preview"
Cohesion: 0.16
Nodes (5): fetch_preview(), ContentTypes, FakeResp, html_resp(), Limits

### Community 13 - "url"
Cohesion: 0.16
Nodes (4): PreviewTests, SectionTests, url(), VisibilityMatrixTests

### Community 14 - "forms_builder.py"
Cohesion: 0.10
Nodes (17): AchievementForm, Meta, CertificationForm, Meta, CustomLinkForm, Meta, LanguageForm, Meta (+9 more)

### Community 15 - "DashboardHeaderTests"
Cohesion: 0.07
Nodes (7): AdminSearchTests, DashboardHeaderTests, LegalPagesTests, MissingProfileTests, ReportFromShareLinkTests, ResendFailureTests, ReservedAndCsrfTests

### Community 16 - "ExportOptions"
Cohesion: 0.11
Nodes (8): ExportForm, build_context(), build_resume_pdf(), ExportOptions, PdfSizeLimitTests, PdfStoryTests, export_pdf(), _page()

### Community 17 - "FieldTests"
Cohesion: 0.09
Nodes (7): Base, ExportAndDeletionTests, FieldTests, LanguageTests, make_project(), make_user(), PurgeTests

### Community 18 - ".visit"
Cohesion: 0.14
Nodes (4): Base, make_project(), OpenTrackingTests, TailoredPageTests

### Community 19 - ".project"
Cohesion: 0.15
Nodes (6): Base, ProjectFormTests, PublicStoryTests, SkillFormTests, SkillProofTests, count()

### Community 21 - "link_fetch.py"
Cohesion: 0.14
Nodes (9): _get(), Blocked, FetchError, _get(), Gone, _is_public(), OwnHost, _read_body() (+1 more)

### Community 22 - "pdf.py"
Cohesion: 0.11
Nodes (11): check_budget(), _items(), link_callback(), PdfError, PdfTooLarge, _photo(), profile_url(), selected_sections() (+3 more)

### Community 23 - ".row"
Cohesion: 0.19
Nodes (7): Base, Claim, fetch(), fetch(), fetch(), ForgetGonePages, Unreferenced

### Community 24 - "services/link_previews.py"
Cohesion: 0.17
Nodes (10): LinkPreview, Meta, _backoff(), _due(), due_rows(), purge_unused(), referenced_hashes(), refresh_row() (+2 more)

### Community 25 - "validators.py"
Cohesion: 0.11
Nodes (10): Migration, Migration, Migration, _http_url(), _parse(), Repo, validate_bio(), validate_headline() (+2 more)

### Community 26 - "process_image"
Cohesion: 0.17
Nodes (7): _clean_copy(), process_image(), _read(), ImageDecoderTests, ImageBombTests, ProcessImageTests, upload()

### Community 27 - "Net"
Cohesion: 0.15
Nodes (5): _is_own_host(), validate_url(), Net, TargetValidation, Addresses

### Community 28 - "url_hash"
Cohesion: 0.14
Nodes (8): enqueue(), ensure_rows(), on_saved(), requeue_for_profile(), url_hash(), NewUrlLimit, EnsureRows, Requeue

### Community 29 - "PinnedBehaviourTests"
Cohesion: 0.12
Nodes (6): decide(), CaptionTests, InvalidProfileFormTests, PinnedBehaviourTests, png_bytes(), TempMedia

### Community 30 - "signals.py"
Cohesion: 0.15
Nodes (8): create_user_profile(), delete_link_preview_file(), delete_project_image_file(), maintain_link_previews(), queue_link_previews(), remember_tailored_links(), same_profile_projects_only(), turn_off_emptied_links()

### Community 31 - "LegacyUpgradeTests"
Cohesion: 0.23
Nodes (3): latest_targets(), LegacyUpgradeTests, migrate_to()

### Community 32 - ".make"
Cohesion: 0.13
Nodes (3): AuthAndOwnershipTests, SectionCrudTests, UploadViewTests

### Community 33 - "_HeadParser"
Cohesion: 0.12
Nodes (6): _text(), clean_text(), _decode(), _HeadParser, parse_metadata(), Charsets

### Community 34 - "RateLimitedMixin"
Cohesion: 0.14
Nodes (8): create_inactive_account(), send_verification_email(), verification_url(), LoginView, PasswordResetView, RateLimitedMixin, RegisterView, ResendVerificationView

### Community 35 - "hit"
Cohesion: 0.17
Nodes (4): _bucket(), hit(), RateLimitTests, worker()

### Community 36 - "expiry_from_choice"
Cohesion: 0.15
Nodes (4): expiry_from_choice(), ShareExpiryTests, CustomExpiryDstTests, ExpiryChoiceTests

### Community 37 - "test_link_fetch.py"
Cohesion: 0.18
Nodes (3): addrinfo(), BlockedTargets, dns()

### Community 38 - "stats.py"
Cohesion: 0.16
Nodes (6): daily_rows(), _per_day(), totals(), admin_login(), stats_view(), media()

### Community 39 - "record_view"
Cohesion: 0.21
Nodes (6): _increment(), record_view(), safe_record_view(), OpportunisticPurgeTests, RecordTests, req()

### Community 40 - "BuilderBase"
Cohesion: 0.12
Nodes (4): BuilderBase, DashboardPageTests, SectionRulesTests, FormValidationTests

### Community 41 - "ProfilePageBase"
Cohesion: 0.12
Nodes (5): LandingTests, ProfilePageBase, QueryBoundTests, RoutingTests, SeoTests

### Community 42 - "_open"
Cohesion: 0.15
Nodes (6): _open(), _pinned_url(), _PinnedAdapter, _Response, Target, _watched_pool()

### Community 43 - "_visitor_today"
Cohesion: 0.13
Nodes (8): Command, ShareLinkOpen, Meta, _purge_if_due(), purge_old_hashes(), record_open(), safe_record_open(), _visitor_today()

### Community 44 - "make_preview_thumbnail"
Cohesion: 0.14
Nodes (5): preview_image_path(), make_preview_thumbnail(), _open_verified(), PreviewDecode, Thumbnail

### Community 45 - "make_image"
Cohesion: 0.23
Nodes (6): ProfileEditTests, photo(), photo(), DashboardQueryTests, project_with_images(), make_image()

### Community 47 - "CustomLink"
Cohesion: 0.21
Nodes (5): CustomLink, Meta, CommandTests, DueAndPurge, PreviewBase

### Community 48 - "ShareLink"
Cohesion: 0.20
Nodes (7): ShareLink, Meta, build(), _project_entry(), serialize(), _value(), _with_projects()

### Community 50 - "PdfPhotoTests"
Cohesion: 0.32
Nodes (3): image_count(), PdfPhotoTests, picture()

### Community 51 - "FormCapTests"
Cohesion: 0.17
Nodes (3): FormCapTests, TextCapTests, validate_long_text()

### Community 52 - "blur.py"
Cohesion: 0.20
Nodes (5): blurred_data_uri(), _render(), _salt(), visitor_hash(), BlurHardeningTests

### Community 53 - "Models"
Cohesion: 0.18
Nodes (9): Models, Task 5: Views, reports, admin, data export, DailyViewCount, Meta, ProfileView, Meta, Report, Meta (+1 more)

### Community 54 - "hide_profile"
Cohesion: 0.19
Nodes (4): hide_profile(), unlock_profile(), LockedProfileTests, ModerationTests

### Community 55 - "Queueing"
Cohesion: 0.15
Nodes (4): _get_executor(), _submit(), _submit_call(), Queueing

### Community 56 - "ReportFormTests"
Cohesion: 0.14
Nodes (3): Base, ReportFormTests, StatsTests

### Community 57 - "Certification"
Cohesion: 0.15
Nodes (9): Task 2: Profile builder (dashboard CRUD), Achievement, Meta, Certification, Meta, Publication, Meta, ToolTechnology (+1 more)

### Community 58 - "share_create"
Cohesion: 0.24
Nodes (9): LinkDetailsForm, active_count(), _details_or_message(), _expiry_or_message(), _own_link(), share_create(), share_details(), share_disable() (+1 more)

### Community 59 - "normalize_url"
Cohesion: 0.21
Nodes (5): normalize_url(), hostname(), is_web_url(), lookup(), Normalise

### Community 60 - "suspend_user"
Cohesion: 0.23
Nodes (4): suspend_user(), unsuspend_user(), mark_verified(), SuspendUnverifiedTests

### Community 63 - "Portman"
Cohesion: 0.15
Nodes (13): Backups, Before launch, Deploying (Render, native Python), Environment variables, First deploy of this version: back up first, Known limitations, planned for v2, License, Link previews (no cron job) (+5 more)

### Community 64 - "LimitTests"
Cohesion: 0.20
Nodes (4): DateRangeTests, LimitTests, validate_date_range(), validate_salary()

### Community 65 - "TestCase"
Cohesion: 0.17
Nodes (5): DashboardCacheTests, PasswordResetLinkTests, RealCompletenessTests, ResendPerAddressTests, ShareLinkRaceTests

### Community 67 - "fake_get"
Cohesion: 0.29
Nodes (3): fake_get(), Page, repo()

### Community 71 - "ProjectForm"
Cohesion: 0.22
Nodes (7): ProjectForm, Meta, _check_room(), validate_featured_count(), validate_image_count(), validate_item_count(), validate_link_count()

### Community 72 - "github_import_view"
Cohesion: 0.22
Nodes (6): GitHubUsernameForm, import_repos(), imported_ids(), ImportResult, github_import_view(), _import()

### Community 73 - "hit_identifier"
Cohesion: 0.18
Nodes (6): _count(), _count_once(), _database_cache(), _digest(), hit_identifier(), _serialised()

### Community 75 - "selected_project_ids"
Cohesion: 0.18
Nodes (3): selected_project_ids(), update_details(), TailoredLinkNeverWidens

### Community 79 - "re"
Cohesion: 0.29
Nodes (7): backfill(), _candidate(), Migration, create_missing_profiles(), Migration, _sanitize(), _sanitize()

### Community 80 - "fetch_repos"
Cohesion: 0.22
Nodes (3): fetch_repos(), GitHubError, _listing()

### Community 81 - "is_bot"
Cohesion: 0.24
Nodes (4): is_bot(), BotUaTests, IsBotTests, PurgeTests

### Community 82 - "AdminLockRaceTests"
Cohesion: 0.24
Nodes (3): AdminLockRaceTests, stale_profile(), valid_then_admin_acts()

### Community 83 - "SessionTests"
Cohesion: 0.20
Nodes (3): HeaderTests, MediaServingTests, SessionTests

### Community 88 - "Base"
Cohesion: 0.22
Nodes (4): AdminPermissionTests, Base, RedirectHeaderTests, UsernameIntegrityTests

### Community 90 - "DatabaseCacheConcurrencyTests"
Cohesion: 0.22
Nodes (3): DatabaseCacheConcurrencyTests, worker(), PurgeCacheCommandTests

### Community 92 - "LoginForm"
Cohesion: 0.25
Nodes (3): LoginForm, find_user(), FindUserTests

### Community 93 - "Education"
Cohesion: 0.29
Nodes (5): EducationForm, Meta, Education, Meta, validate_year()

### Community 97 - "Global Constraints"
Cohesion: 0.29
Nodes (6): Global Constraints, Portman v1 Implementation Plan, Task 1: Foundation, accounts and email verification, Task 3: Public profile, visibility and sharing, Task 4: Resume PDF export, Task 6: Hardening, docs and final polish

### Community 98 - "WorkExperience"
Cohesion: 0.29
Nodes (4): WorkExperienceForm, Meta, WorkExperience, Meta

### Community 100 - "profile_urls"
Cohesion: 0.33
Nodes (3): profile_urls(), urls_for(), urls_from()

### Community 115 - "Portman v1 extras plan"
Cohesion: 0.40
Nodes (4): Data model (one migration, built first), Features, Global constraints, Portman v1 extras plan

## Knowledge Gaps
- **63 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Profile` connect `Profile` to `.make_user`, `models.py`, `views_dashboard.py`, `change_username`, `views_public.py`, `admin.py`, `forms_builder.py`, `DashboardHeaderTests`, `services/link_previews.py`, `validators.py`, `url_hash`, `signals.py`, `RateLimitedMixin`, `stats.py`, `Models`, `hide_profile`, `share_create`, `suspend_user`, `github_import_view`, `AdminLockRaceTests`, `Global Constraints`, `AdminUserTests`?**
  _High betweenness centrality (0.067) - this node is a cross-community bridge._
- **Are the 30 inferred relationships involving `Profile` (e.g. with `Models` and `Modules`) actually correct?**
  _`Profile` has 30 INFERRED edges - model-reasoned connections that need verification._
- **Should `.make_user` be split into smaller, more focused modules?**
  _Cohesion score 0.05004389815627744 - nodes in this community are weakly interconnected._
- **Why does `FormCapTests` connect `FormCapTests` to `models.py`?**
  _High betweenness centrality (0.029) - this node is a cross-community bridge._
- **Should `models.py` be split into smaller, more focused modules?**
  _Cohesion score 0.1258741258741259 - nodes in this community are weakly interconnected._
- **Why does `ShareLink` connect `ShareLink` to `models.py`, `Profile`, `create_link`, `DashboardHeaderTests`, `FieldTests`, `signals.py`, `_visitor_today`, `services/__init__.py`, `Models`, `share_create`, `selected_project_ids`, `Global Constraints`?**
  _High betweenness centrality (0.026) - this node is a cross-community bridge._
- **Should `Profile` be split into smaller, more focused modules?**
  _Cohesion score 0.06944444444444445 - nodes in this community are weakly interconnected._