# Graph Report - s  (2026-12-26)

## Corpus Check
- 115 files · ~38,814 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 2 file(s) not represented in the graph (top: .ttf 2)

## Summary
- 1442 nodes · 3019 edges · 86 communities (50 shown, 36 thin omitted)
- Extraction: 96% EXTRACTED · 4% INFERRED · 0% AMBIGUOUS · INFERRED: 122 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- .make_user
- make_image
- views_dashboard.py
- validators.py
- django_db
- hit
- views_share.py
- hide_profile
- .login
- ShareLink
- views_public.py
- .post
- forms_builder.py
- url
- views_accounts.py
- views_reports.py
- views_settings.py
- Models
- AdminLoginRateLimitTests
- accounts.py
- ShareDashboardTests
- checks.py
- admin.py
- LegacyUpgradeTests
- TestCase
- ProfilePageBase
- test_auth.py
- pdf.py
- expiry_from_choice
- ratelimit.py
- UsernameRedirect
- change_username
- views_counter.py
- suspend_user
- views_export.py
- forms.py
- create_link
- record_view
- FormCapTests
- action
- Profile
- export_pdf
- ExportTests
- Project
- match_key
- is_bot
- .make
- BuilderBase
- settings.py
- PinnedBehaviourTests
- SessionTests
- SignalTests
- Education
- .setUp
- SectionCrudTests
- SectionRulesTests
- Base
- ViewIntegrationTests
- Global Constraints
- link_callback
- AdminUserTests
- ProjectImageTests
- ReorderTests
- purge_cache.py
- HardeningFixTests
- LoggingConfigTests
- PdfBase
- PdfSizeLimitTests
- PublicPrivacyTests
- HiddenPhotoTests
- NoLeakTests
- Certification
- UniqueEmailUserChangeForm
- 0027_suspend_legacy_inactive.py
- secrets
- summary
- SettingsTests
- DashboardPageTests

## God Nodes (most connected - your core abstractions)
1. `Profile` - 49 edges
2. `url()` - 35 edges
3. `create_link()` - 29 edges
4. `make_image()` - 27 edges
5. `hit()` - 24 edges
6. `process_image()` - 23 edges
7. `ShareDashboardTests` - 22 edges
8. `ShareLink` - 20 edges
9. `ExportViewTests` - 19 edges
10. `Project` - 17 edges

## Surprising Connections (you probably didn't know these)
- `Task 1: Foundation, accounts and email verification` --references--> `Profile`  [INFERRED]
  docs/plans/v1-plan.md → portman/models.py
- `Task 3: Public profile, visibility and sharing` --references--> `ShareLink`  [INFERRED]
  docs/plans/v1-plan.md → portman/models.py
- `Models` --references--> `Profile`  [INFERRED]
  docs/architecture.md → portman/models.py
- `Models` --references--> `WorkExperience`  [INFERRED]
  docs/architecture.md → portman/models.py
- `Task 2: Profile builder (dashboard CRUD)` --references--> `WorkExperience`  [INFERRED]
  docs/plans/v1-plan.md → portman/models.py

## Import Cycles
- None detected.

## Communities (86 total, 36 thin omitted)

### Community 0 - ".make_user"
Cohesion: 0.05
Nodes (12): apply_change(), _peek_uid(), make_token(), AuthTestCase, DeleteAccountTests, LoginTests, PasswordResetTests, signup_data() (+4 more)

### Community 1 - "make_image"
Cohesion: 0.06
Nodes (18): blurred_data_uri(), _render(), _clean_copy(), _open_verified(), process_image(), _read(), ProfileEditTests, photo() (+10 more)

### Community 2 - "views_dashboard.py"
Cohesion: 0.06
Nodes (32): Migration, refuse_duplicate_emails(), Check, Completeness, compute(), _has_rows(), Suggestion, move() (+24 more)

### Community 3 - "validators.py"
Cohesion: 0.06
Nodes (19): Migration, Migration, Migration, Migration, DateRangeTests, LimitTests, UsernameValidatorTests, _check_room() (+11 more)

### Community 4 - "django_db"
Cohesion: 0.05
Nodes (21): Migration, Migration, Migration, Migration, Migration, Migration, Migration, Migration (+13 more)

### Community 5 - "hit"
Cohesion: 0.05
Nodes (21): _bucket(), client_ip(), hit(), DatabaseCacheConcurrencyTests, worker(), PurgeCacheCommandTests, RateLimitTests, worker() (+13 more)

### Community 6 - "views_share.py"
Cohesion: 0.08
Nodes (22): ExpiryForm, backfill(), _candidate(), Migration, create_missing_profiles(), Migration, _sanitize(), get_user_profile() (+14 more)

### Community 7 - "hide_profile"
Cohesion: 0.06
Nodes (10): hide_profile(), AdminLockRaceTests, stale_profile(), valid_then_admin_acts(), LockedProfileTests, AdminActionTests, Base, ModerationTests (+2 more)

### Community 8 - ".login"
Cohesion: 0.09
Nodes (8): make_token(), AccessTests, AccountLinkTests, Base, EmailChangeTests, PasswordTests, UsernameViewTests, EmailChangeFixTests

### Community 10 - "ShareLink"
Cohesion: 0.06
Nodes (9): ShareLink, Meta, AdminSearchTests, DashboardHeaderTests, LegalPagesTests, MissingProfileTests, ReportFromShareLinkTests, ResendFailureTests (+1 more)

### Community 11 - "views_public.py"
Cohesion: 0.09
Nodes (13): Request flow, job_preferences(), portfolio_sections(), find_redirect(), Access, _apply_headers(), _countable(), _is_owner() (+5 more)

### Community 12 - ".post"
Cohesion: 0.14
Nodes (5): ExportViewTests, font_sizes(), ModernLongResumeTests, text_of(), UnicodeTests

### Community 13 - "forms_builder.py"
Cohesion: 0.10
Nodes (19): AchievementForm, Meta, CertificationForm, Meta, CustomLinkForm, Meta, OwnedForm, ProfileEditForm (+11 more)

### Community 14 - "url"
Cohesion: 0.18
Nodes (4): PreviewTests, SectionTests, url(), VisibilityMatrixTests

### Community 15 - "views_accounts.py"
Cohesion: 0.12
Nodes (9): DeleteAccountForm, delete_account(), LoginView, PasswordResetView, RateLimitedMixin, RegisterView, ResendVerificationView, too_many_requests() (+1 more)

### Community 16 - "views_reports.py"
Cohesion: 0.11
Nodes (5): ReportForm, admin_login(), csrf_failure(), media(), report_profile()

### Community 17 - "views_settings.py"
Cohesion: 0.19
Nodes (12): AccountPasswordForm, EmailChangeForm, UsernameChangeForm, send_change_email(), account(), _blank_forms(), change_email(), change_password() (+4 more)

### Community 18 - "Models"
Cohesion: 0.11
Nodes (16): Models, Portman architecture (v1), URL map, Task 2: Profile builder (dashboard CRUD), Achievement, Meta, CustomLink, Meta (+8 more)

### Community 19 - "AdminLoginRateLimitTests"
Cohesion: 0.12
Nodes (4): hit_user(), AdminLoginRateLimitTests, LoginPerNameLimitTests, WindowExpiryTests

### Community 20 - "accounts.py"
Cohesion: 0.11
Nodes (8): LoginForm, create_inactive_account(), delete_account(), _files(), find_user(), is_unverified(), send_verification_email(), verification_url()

### Community 22 - "checks.py"
Cohesion: 0.12
Nodes (4): PortmanConfig, production_config_check(), DeployCheckTests, ProductionConfigCheckTests

### Community 23 - "admin.py"
Cohesion: 0.16
Nodes (13): AchievementAdmin, CertificationAdmin, CustomUserAdmin, EducationAdmin, ProjectAdmin, PublicationAdmin, SkillAdmin, ToolTechnologyAdmin (+5 more)

### Community 24 - "LegacyUpgradeTests"
Cohesion: 0.23
Nodes (3): latest_targets(), LegacyUpgradeTests, migrate_to()

### Community 25 - "TestCase"
Cohesion: 0.12
Nodes (8): DashboardCacheTests, FindUserTests, InvalidProfileFormTests, PasswordResetLinkTests, RealCompletenessTests, ResendPerAddressTests, ShareLinkRaceTests, SignupNameTests

### Community 26 - "ProfilePageBase"
Cohesion: 0.11
Nodes (5): LandingTests, ProfilePageBase, QueryBoundTests, RoutingTests, SeoTests

### Community 27 - "test_auth.py"
Cohesion: 0.18
Nodes (3): _fingerprint(), read_token(), VerificationError

### Community 28 - "pdf.py"
Cohesion: 0.17
Nodes (9): build_context(), build_resume_pdf(), check_budget(), _items(), PdfError, PdfTooLarge, profile_url(), selected_sections() (+1 more)

### Community 29 - "expiry_from_choice"
Cohesion: 0.15
Nodes (4): expiry_from_choice(), ShareExpiryTests, CustomExpiryDstTests, ExpiryChoiceTests

### Community 30 - "ratelimit.py"
Cohesion: 0.16
Nodes (6): _count(), _count_once(), _database_cache(), _digest(), hit_identifier(), _serialised()

### Community 31 - "UsernameRedirect"
Cohesion: 0.17
Nodes (10): Task 5: Views, reports, admin, data export, DailyViewCount, Meta, ProfileView, Meta, UsernameRedirect, build(), _project_entry() (+2 more)

### Community 32 - "change_username"
Cohesion: 0.18
Nodes (4): change_username(), UsernameChangeError, validate_change(), UsernameServiceTests

### Community 33 - "views_counter.py"
Cohesion: 0.17
Nodes (6): Command, _purge_if_due(), purge_old_hashes(), safe_record_view(), _salt(), visitor_hash()

### Community 34 - "suspend_user"
Cohesion: 0.17
Nodes (6): suspend_user(), unsuspend_user(), mark_verified(), read_token(), SuspendUnverifiedTests, verify_email()

### Community 36 - "forms.py"
Cohesion: 0.14
Nodes (4): _PasswordConfirmedForm, ResendVerificationForm, SignUpForm, email_in_use()

### Community 37 - "create_link"
Cohesion: 0.19
Nodes (3): create_link(), ShareHardeningTests, KeyTests

### Community 38 - "record_view"
Cohesion: 0.26
Nodes (5): _increment(), record_view(), OpportunisticPurgeTests, RecordTests, req()

### Community 39 - "FormCapTests"
Cohesion: 0.17
Nodes (3): FormCapTests, TextCapTests, validate_long_text()

### Community 40 - "action"
Cohesion: 0.20
Nodes (3): ProfileAdmin, ReportAdmin, unlock_profile()

### Community 42 - "Profile"
Cohesion: 0.20
Nodes (5): Modules, ProfileInline, Profile, create_user_profile(), delete_project_image_file()

### Community 43 - "export_pdf"
Cohesion: 0.21
Nodes (4): ExportForm, ExportOptions, export_pdf(), _page()

### Community 46 - "Project"
Cohesion: 0.18
Nodes (7): ProjectInline, SkillInline, Project, Meta, Skill, Meta, CompletenessTests

### Community 48 - "is_bot"
Cohesion: 0.22
Nodes (4): is_bot(), BotUaTests, IsBotTests, PurgeTests

### Community 50 - "BuilderBase"
Cohesion: 0.18
Nodes (3): BuilderBase, VisibilityTests, FormValidationTests

### Community 53 - "SessionTests"
Cohesion: 0.20
Nodes (3): HeaderTests, MediaServingTests, SessionTests

### Community 54 - "SignalTests"
Cohesion: 0.20
Nodes (3): CaptionTests, SignalTests, TempMedia

### Community 55 - "Education"
Cohesion: 0.25
Nodes (6): EducationInline, EducationForm, Meta, Education, Meta, validate_year()

### Community 59 - "Base"
Cohesion: 0.25
Nodes (4): AdminPermissionTests, Base, RedirectHeaderTests, UsernameIntegrityTests

### Community 61 - "Global Constraints"
Cohesion: 0.29
Nodes (6): Global Constraints, Portman v1 Implementation Plan, Task 1: Foundation, accounts and email verification, Task 3: Public profile, visibility and sharing, Task 4: Resume PDF export, Task 6: Hardening, docs and final polish

### Community 62 - "link_callback"
Cohesion: 0.33
Nodes (3): link_callback(), _within(), LinkCallbackTests

### Community 74 - "Certification"
Cohesion: 0.50
Nodes (3): CertificationInline, Certification, Meta

## Knowledge Gaps
- **36 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Profile` connect `Profile` to `.make_user`, `views_dashboard.py`, `views_share.py`, `hide_profile`, `models.py`, `ShareLink`, `views_public.py`, `forms_builder.py`, `views_reports.py`, `Models`, `accounts.py`, `admin.py`, `test_auth.py`, `change_username`, `suspend_user`, `forms.py`, `action`, `Global Constraints`, `AdminUserTests`?**
  _High betweenness centrality (0.107) - this node is a cross-community bridge._
- **Are the 28 inferred relationships involving `Profile` (e.g. with `Models` and `Modules`) actually correct?**
  _`Profile` has 28 INFERRED edges - model-reasoned connections that need verification._
- **Should `.make_user` be split into smaller, more focused modules?**
  _Cohesion score 0.05004389815627744 - nodes in this community are weakly interconnected._
- **Why does `PinnedBehaviourTests` connect `PinnedBehaviourTests` to `make_image`, `models.py`, `TestCase`, `suspend_user`, `SignalTests`?**
  _High betweenness centrality (0.028) - this node is a cross-community bridge._
- **Should `make_image` be split into smaller, more focused modules?**
  _Cohesion score 0.061952074810052604 - nodes in this community are weakly interconnected._
- **Why does `SignupTests` connect `.make_user` to `test_auth.py`, `Profile`?**
  _High betweenness centrality (0.028) - this node is a cross-community bridge._
- **Should `views_dashboard.py` be split into smaller, more focused modules?**
  _Cohesion score 0.06312098188194039 - nodes in this community are weakly interconnected._