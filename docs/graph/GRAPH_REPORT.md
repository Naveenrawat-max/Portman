# Graph Report - portman_src  (2026-12-26)

## Corpus Check
- 103 files · ~33,872 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 2 file(s) not represented in the graph (top: .ttf 2)

## Summary
- 1224 nodes · 2565 edges · 65 communities (40 shown, 25 thin omitted)
- Extraction: 96% EXTRACTED · 4% INFERRED · 0% AMBIGUOUS · INFERRED: 109 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- models.py
- .make_user
- make_image
- change_username
- django_db
- ratelimit.py
- .login
- pdf.py
- validators.py
- ShareLink
- .post
- views_public.py
- Profile
- forms_builder.py
- Models
- url
- email_change.py
- AdminActionTests
- forms.py
- admin.py
- views_settings.py
- completeness.py
- views_dashboard.py
- views_accounts.py
- views_share.py
- ShareDashboardTests
- views_export.py
- ProfilePageBase
- views_counter.py
- create_link
- expiry_from_choice
- ProfileView
- ExportTests
- Base
- MatchKeyTests
- record_view
- .make
- BuilderBase
- action
- is_bot
- SessionTests
- Education
- .setUp
- SectionCrudTests
- SectionRulesTests
- ViewIntegrationTests
- ordering.py
- Global Constraints
- create_inactive_account
- ProjectImageTests
- ReorderTests
- PublicPrivacyTests
- django_views_decorators_http
- HiddenPhotoTests
- NoLeakTests
- django_shortcuts
- Certification
- report_profile
- DashboardPageTests
- ProjectImage

## God Nodes (most connected - your core abstractions)
1. `Profile` - 43 edges
2. `url()` - 35 edges
3. `create_link()` - 25 edges
4. `make_image()` - 25 edges
5. `ShareDashboardTests` - 22 edges
6. `ShareLink` - 20 edges
7. `process_image()` - 20 edges
8. `ExportViewTests` - 19 edges
9. `Project` - 17 edges
10. `record_view()` - 17 edges

## Surprising Connections (you probably didn't know these)
- `Task 1: Foundation, accounts and email verification` --references--> `Profile`  [INFERRED]
  docs/plans/v1-plan.md → portman/models.py
- `Task 3: Public profile, visibility and sharing` --references--> `ShareLink`  [INFERRED]
  docs/plans/v1-plan.md → portman/models.py
- `Models` --references--> `Profile`  [INFERRED]
  docs/architecture.md → portman/models.py
- `Models` --references--> `Education`  [INFERRED]
  docs/architecture.md → portman/models.py
- `Task 2: Profile builder (dashboard CRUD)` --references--> `Education`  [INFERRED]
  docs/plans/v1-plan.md → portman/models.py

## Import Cycles
- None detected.

## Communities (65 total, 25 thin omitted)

### Community 0 - "models.py"
Cohesion: 0.06
Nodes (8): main(), generate_share_key(), Section, daily_rows(), _per_day(), totals(), section_urls(), stats_view()

### Community 1 - ".make_user"
Cohesion: 0.05
Nodes (11): delete_account(), _files(), make_token(), AuthTestCase, DeleteAccountTests, LoginTests, PasswordResetTests, signup_data() (+3 more)

### Community 2 - "make_image"
Cohesion: 0.08
Nodes (15): blurred_data_uri(), _render(), _clean_copy(), _open_verified(), process_image(), _read(), ProfileEditTests, photo() (+7 more)

### Community 3 - "change_username"
Cohesion: 0.06
Nodes (17): backfill(), _candidate(), Migration, create_missing_profiles(), Migration, _sanitize(), change_username(), UsernameChangeError (+9 more)

### Community 4 - "django_db"
Cohesion: 0.05
Nodes (21): Migration, Migration, Migration, Migration, Migration, Migration, Migration, Migration (+13 more)

### Community 5 - "ratelimit.py"
Cohesion: 0.06
Nodes (18): client_ip(), _count(), hit(), hit_user(), RateLimitTests, WindowExpiryTests, Backups, Before launch (+10 more)

### Community 6 - ".login"
Cohesion: 0.09
Nodes (9): make_token(), send_change_email(), AccessTests, AccountLinkTests, Base, EmailChangeTests, PasswordTests, UsernameViewTests (+1 more)

### Community 7 - "pdf.py"
Cohesion: 0.06
Nodes (14): PortmanConfig, production_config_check(), build_context(), build_resume_pdf(), _items(), link_callback(), PdfError, profile_url() (+6 more)

### Community 8 - "validators.py"
Cohesion: 0.07
Nodes (16): Migration, Migration, DateRangeTests, LimitTests, UsernameValidatorTests, _check_room(), validate_bio(), validate_date_range() (+8 more)

### Community 9 - "ShareLink"
Cohesion: 0.06
Nodes (14): ShareLink, Meta, UsernameRedirect, build(), _project_entry(), serialize(), _value(), AdminSearchTests (+6 more)

### Community 10 - ".post"
Cohesion: 0.10
Nodes (8): ExportViewTests, font_sizes(), HardeningFixTests, LayoutTests, ModernLongResumeTests, PdfBase, text_of(), UnicodeTests

### Community 11 - "views_public.py"
Cohesion: 0.09
Nodes (13): job_preferences(), portfolio_sections(), find_redirect(), Access, decide(), _apply_headers(), _countable(), _is_owner() (+5 more)

### Community 12 - "Profile"
Cohesion: 0.11
Nodes (10): Modules, Profile, hide_profile(), suspend_user(), unlock_profile(), unsuspend_user(), mark_verified(), LockedProfileTests (+2 more)

### Community 13 - "forms_builder.py"
Cohesion: 0.10
Nodes (19): AchievementForm, Meta, CertificationForm, Meta, CustomLinkForm, Meta, OwnedForm, ProfileEditForm (+11 more)

### Community 14 - "Models"
Cohesion: 0.10
Nodes (19): Models, Portman architecture (v1), Request flow, URL map, Task 2: Profile builder (dashboard CRUD), SkillInline, WorkExperienceInline, Achievement (+11 more)

### Community 15 - "url"
Cohesion: 0.18
Nodes (4): PreviewTests, SectionTests, url(), VisibilityMatrixTests

### Community 16 - "email_change.py"
Cohesion: 0.13
Nodes (8): apply_change(), _fingerprint(), _peek_uid(), read_token(), read_token(), VerificationError, verify_email(), confirm_email_change()

### Community 17 - "AdminActionTests"
Cohesion: 0.11
Nodes (4): AdminActionTests, Base, ReportFormTests, StatsTests

### Community 18 - "forms.py"
Cohesion: 0.12
Nodes (6): LoginForm, _PasswordConfirmedForm, SignUpForm, email_in_use(), find_user(), is_unverified()

### Community 19 - "admin.py"
Cohesion: 0.13
Nodes (16): AchievementAdmin, CertificationAdmin, CustomUserAdmin, EducationAdmin, ProfileInline, ProjectAdmin, ProjectInline, PublicationAdmin (+8 more)

### Community 20 - "views_settings.py"
Cohesion: 0.21
Nodes (12): AccountPasswordForm, EmailChangeForm, UsernameChangeForm, too_many_requests(), account(), _blank_forms(), change_email(), change_password() (+4 more)

### Community 21 - "completeness.py"
Cohesion: 0.12
Nodes (8): Check, Completeness, compute(), _has_rows(), Suggestion, CompletenessTests, CompletenessQueryTests, TemplateTests

### Community 22 - "views_dashboard.py"
Cohesion: 0.25
Nodes (17): add_project_image(), dashboard(), delete_project_image(), edit_profile(), _form_page(), _int_or_none(), _items(), move_project_image() (+9 more)

### Community 23 - "views_accounts.py"
Cohesion: 0.13
Nodes (9): DeleteAccountForm, ResendVerificationForm, delete_account(), LoginView, PasswordResetView, RateLimitedMixin, RegisterView, ResendVerificationView (+1 more)

### Community 24 - "views_share.py"
Cohesion: 0.18
Nodes (11): ExpiryForm, get_user_profile(), active_count(), _expiry_or_message(), _link_url(), _own_link(), qr_svg(), share() (+3 more)

### Community 26 - "views_export.py"
Cohesion: 0.14
Nodes (4): ExportForm, ExportOptions, export_pdf(), _page()

### Community 27 - "ProfilePageBase"
Cohesion: 0.11
Nodes (5): LandingTests, ProfilePageBase, QueryBoundTests, RoutingTests, SeoTests

### Community 28 - "views_counter.py"
Cohesion: 0.18
Nodes (7): DailyViewCount, Meta, _increment(), safe_record_view(), _salt(), summary(), visitor_hash()

### Community 29 - "create_link"
Cohesion: 0.19
Nodes (3): create_link(), ShareHardeningTests, KeyTests

### Community 30 - "expiry_from_choice"
Cohesion: 0.20
Nodes (3): expiry_from_choice(), CustomExpiryDstTests, ExpiryChoiceTests

### Community 31 - "ProfileView"
Cohesion: 0.17
Nodes (6): Task 5: Views, reports, admin, data export, Command, ProfileView, Meta, _purge_if_due(), purge_old_hashes()

### Community 33 - "Base"
Cohesion: 0.17
Nodes (5): AdminPermissionTests, Base, OpportunisticPurgeTests, RedirectHeaderTests, UsernameIntegrityTests

### Community 35 - "record_view"
Cohesion: 0.40
Nodes (3): record_view(), RecordTests, req()

### Community 37 - "BuilderBase"
Cohesion: 0.18
Nodes (3): BuilderBase, VisibilityTests, FormValidationTests

### Community 39 - "is_bot"
Cohesion: 0.24
Nodes (4): is_bot(), BotUaTests, IsBotTests, PurgeTests

### Community 40 - "SessionTests"
Cohesion: 0.20
Nodes (3): HeaderTests, MediaServingTests, SessionTests

### Community 41 - "Education"
Cohesion: 0.25
Nodes (6): EducationInline, EducationForm, Meta, Education, Meta, validate_year()

### Community 47 - "Global Constraints"
Cohesion: 0.29
Nodes (6): Global Constraints, Portman v1 Implementation Plan, Task 1: Foundation, accounts and email verification, Task 3: Public profile, visibility and sharing, Task 4: Resume PDF export, Task 6: Hardening, docs and final polish

### Community 48 - "create_inactive_account"
Cohesion: 0.29
Nodes (3): create_inactive_account(), send_verification_email(), verification_url()

### Community 56 - "Certification"
Cohesion: 0.50
Nodes (3): CertificationInline, Certification, Meta

## Knowledge Gaps
- **25 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Profile` connect `Profile` to `models.py`, `.make_user`, `change_username`, `ShareLink`, `views_public.py`, `forms_builder.py`, `Models`, `forms.py`, `admin.py`, `views_dashboard.py`, `views_share.py`, `Global Constraints`, `create_inactive_account`, `PublicPrivacyTests`, `report_profile`?**
  _High betweenness centrality (0.078) - this node is a cross-community bridge._
- **Are the 25 inferred relationships involving `Profile` (e.g. with `Models` and `Modules`) actually correct?**
  _`Profile` has 25 INFERRED edges - model-reasoned connections that need verification._
- **Should `models.py` be split into smaller, more focused modules?**
  _Cohesion score 0.06332992849846783 - nodes in this community are weakly interconnected._
- **Why does `ShareLink` connect `ShareLink` to `models.py`, `Models`, `views_share.py`, `ShareDashboardTests`, `create_link`, `Global Constraints`?**
  _High betweenness centrality (0.032) - this node is a cross-community bridge._
- **Should `.make_user` be split into smaller, more focused modules?**
  _Cohesion score 0.051923076923076926 - nodes in this community are weakly interconnected._
- **Why does `change_username()` connect `change_username` to `models.py`, `ShareLink`, `Profile`, `views_settings.py`?**
  _High betweenness centrality (0.030) - this node is a cross-community bridge._
- **Should `make_image` be split into smaller, more focused modules?**
  _Cohesion score 0.07510204081632653 - nodes in this community are weakly interconnected._