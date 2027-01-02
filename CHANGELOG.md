# Changelog

All notable changes to the IT Helpdesk Ticketing System. Dates are UTC.
Versions follow [Semantic Versioning](https://semver.org/); the format
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Staff reporting tests cover role spoofing, reassigned closed tickets and the distinction between zero compliance and an empty sample.
- Staff CSV includes first-response SLA outcomes for all currently assigned tickets, including closed tickets. The rate follows reassignment and does not identify the responder. Unassessed rates are blank.
- Staff CSV regression coverage separates current assignments from first resolution credit when resolution events arrive out of order.
- Monthly CSV appends SLA met, assessed and compliance percentage columns using the dashboard scope and calculation. An empty percentage means no assessed responses.
- Dashboard ownership tests verify that monthly and SLA statistics use the same timestamp and owner as the ticket page.
- Staff-only GET /reports/staff.csv lists active technicians and admins with current assignments, first resolutions credited to the original actor and mean resolution minutes (blank if none).
- Dashboard monthly SLA compliance divides timely responses by met, breached and overdue tickets in the viewer's scope. Pending and untracked tickets are excluded.
- With JavaScript enabled, staff confirm the selected ticket count and target status or assignee before submission. Cancel keeps the selection.
- Staff can select or clear tickets on the current page with an accessible selection count. Off-page and filtered-out tickets are unaffected.
- Bulk actions return to the same dashboard search, filters and page via a locally generated URL.
- Incomplete bulk forms explain the missing choice on the dashboard. Unsupported operations and forged status values remain invalid.
- Staff see a workload warning when active assignments differ by five or more between eligible accounts. Idle staff count as zero. Unassigned tickets and inactive accounts are excluded. No tickets move automatically.
- Download the monthly dashboard table as UTF-8 CSV. Account visibility applies independently of search filters. Blank response averages mean no recorded measurements.
- Regression coverage verifies bulk assignment permissions, rollback on notification errors and idempotent reassignment.
- Staff can assign up to 50 selected tickets to active support accounts. A changed assignee or status cancels the whole batch. Assignments preserve status and record notifications and audit history.
- Monthly performance groups visible tickets by UTC creation month for the latest 12 months with tickets. Outcomes reflect current status and average minutes exclude missing or negative first responses.
- Browser recovery coverage now waits for the recorded retry deadline and allows time for CLI startup on busy hosts.
- Staff may update up to 50 selected ticket statuses together. A missing ticket or changed status cancels the batch. Assignments stay intact and events share a transaction.
- Staff can compare first and latest active tickets for ten recent matching titles. SQLite NOCASE ignores ASCII case and TRIM removes surrounding spaces. No tickets are merged.
- Response SLA attainment divides Met by Met plus Breached plus Overdue for visible tickets. Pending and untracked cases are excluded.
- Average minutes to first response use visible tickets with recorded SLA responses at or after creation.
- Show staff the number of Open and In Progress tickets per assignee, including the unassigned queue.
- Staff can compare average minutes to first recorded resolution by the actor who resolved each ticket. Ties use history ID.
- Group visible Open and In Progress tickets by elapsed UTC age under 24 hours, 1–6 days or at least a week.
- Break down time to first resolution by current ticket priority, using the same visibility rules as the overall average.
- Count visible tickets that moved from Resolved or Closed to Open or In Progress at least once.
- Show average time to first recorded resolution for tickets visible to the dashboard user.
- Use double quotes to match literal percent and underscore characters in ticket searches.
- Check the verified certificate served by local Caddy when `HELPDESK_TLS_HOST` is set.
- Add optional Linux host memory monitoring to `ops-check`.
- Route failures of the example Gunicorn web unit through the existing systemd alert template.
- `docs/PROJECT_STRUCTURE.md`: how the repository is organised, where to make a change, and how to work on it in VS Code.
- `docs/DEVELOPER_REFERENCE.md`: the README's technical sections (architecture, migrations, SLA definitions, security design, the tests in each file and the roadmap), moved unchanged. The README is now a short overview: what the helpdesk does, screenshots, roles, a quick local demonstration, where to read more and the project's status.
- Shared VS Code workspace files in `.vscode/`: the interpreter, the Test Explorer, tasks for the set-up, start, test and syntax-check commands, and debug configurations. They hold no secrets and no machine-specific paths; any other file in `.vscode/` stays personal (`.gitignore`).
- The project website in `website/`, for GitHub Pages: a static product page that presents the helpdesk (what it does, real screenshots and where to get it) with light and dark themes, and an in-browser simulation of the employee, technician and administrator roles using the public demo's fictional data. It is plain HTML, CSS and JavaScript with self-hosted fonts: no framework, no build step and no requests to other sites. The application never reads the folder.
- `.github/workflows/pages.yml`: checks the website on pull requests (`website/tools/check_site.py` for the files, secrets, links and page structure that would be published, its own tests, and browser tests in headless Chromium) and, on `main`, publishes only `website/public` to GitHub Pages. Publishing starts once GitHub Pages is switched on with GitHub Actions as the source.
- `THIRD_PARTY_NOTICES.md`: the website's typefaces, Atkinson Hyperlegible Next and Mono (SIL Open Font License 1.1).

### Changed
- Gunicorn 26.2.0 → 27.0.1 (#18), with `requirements.lock` regenerated to match. Gunicorn 27 refuses a request whose `Transfer-Encoding` does not end with `chunked` (400); Caddy never sends one. The rest of the release fixes workers the helpdesk does not use (ASGI, gthread), and every setting in `deploy/gunicorn.conf.py` is unchanged.

### Fixed
- Check the offsite archive checksum even when its size matches.
- Ignore impossible backup dates during discovery and retention without deleting the affected files.
- Warn if the newest local backup lacks a separate matching offsite archive and manifest.
- Flag future-dated local and off-server backups in `ops-check`.
- Report damaged or future-dated restoration drills instead of accepting an older successful result.
- Reject unknown worker states and invalid or implausibly future heartbeat timestamps in `ops-check`.
- Wait for the new notification worker heartbeat before declaring a demo update ready.
- Treat SLA timestamps containing an embedded NUL as Not Tracked on the dashboard, matching the ticket page.
- Keep fractional SLA deadlines and first responses readable by saving them at millisecond precision.
- Delete a backup whose manifest cannot be written, and an off-server copy that fails, instead of leaving half of it behind.
- Write backups to disks without hard links, such as FAT and exFAT.
- Reconnect to the mail server after a `421` reply; before, the next message failed too and had to wait for a retry.
- Verify audit archives whose values contain a Unicode line separator such as U+2028, instead of calling them invalid.
- The demo sweep also deletes the journal of a demo copy whose creation was interrupted.
- `update-demo-server.sh` also rolls back when the database cannot be migrated (before, the script ended with the site stopped), and puts the database back when the new release had migrated it (before, the previous release refused it).
- `install-demo-server.sh` explains that the hostname does not resolve instead of stopping without a message.
- Website: in the simulation, a ticket keeps its assignee when their role changes to user; before, saving a status change silently unassigned it.
- Website: after an update, a returning visitor could get the new page with the old cached stylesheet, and the footer collapsed into a one-letter column until the cache expired. Stylesheet and script links now carry a version from the file's contents (`?v=`), written by `website/tools/stamp_assets.py` and enforced by `check_site.py`.

## [1.0.1] - 2026-12-01

ARM64 support and a NZ$0 public demo ([release notes](docs/RELEASE_NOTES_1.0.1.md)). No migration, no dependency change, no setting change.

### Added
- ARM64 (aarch64) servers, such as Oracle Cloud's Always Free Ampere A1 VMs, are supported. The runbook picks the uv build and Python path for the server's processor, with a pinned checksum for each. `requirements.lock` already carries the aarch64 wheel hashes, so the same lock installs on both architectures. CI runs the unit, browser, runbook and demo-install jobs on `ubuntu-24.04-arm` as well as x86-64.
- `demo-install` workflow: installs the public demo with `install-demo-server.sh` on fresh x86-64 and ARM64 runners, checks it from outside, restarts every service, updates to a new release, and confirms that a release which cannot start is rolled back automatically.
- `demo-uptime` workflow: free monitoring of the hosted demo (`/healthz` every 3 hours, the full outside check daily) once the `DEMO_URL` repository variable is set.
- Documentation for a NZ$0 demo: Oracle Cloud Always Free with DuckDNS (allowances, card and idle-instance conditions, console steps, free monitoring and recovery), and an evaluation of Render's free tier as the fallback.

### Fixed
- `install-demo-server.sh` works on clouds that translate the public address (`PUBLIC_IP`). It uses Oracle's own iptables rules instead of stacking ufw on top, refuses root SSH sign-in when run through `sudo` from an ordinary account, and adds swap only on servers with less than 2 GB of memory.
- `update-demo-server.sh` rolls back when the new release fails to start; before, the failed start ended the script first.
- `verify_public_demo.py` accepts `--cafile` and `--cert-min-days`, for test servers with their own certificate authority.

## [1.0.0] - 2026-12-01

First stable release and first open-source release (MIT). The same
application as 1.0.0-rc2, plus the interface fixes and the optional public
demo mode below. No database migration (schema version 10), no dependency
changes, and no setting changes for an existing installation.

### Added
- The project is open source under the MIT License (`LICENSE`) (#27).
- Public demo mode, off unless `HELPDESK_DEMO_MODE=1` (#27). Visitors choose Employee, Technician or Administrator under "Explore the demo" and get a private, disposable copy of fictional data, deleted on logout or after `HELPDESK_DEMO_TTL_MINUTES`. In demo mode, password sign-in, password changes and every account change are refused, real email is refused, starting a demo and ticket changes are rate limited, and copies are capped in number and size. A simulated inbox shows the notifications. `flask demo-sweep` and `helpdesk-demo-sweep.timer` remove expired copies. See `docs/PUBLIC_DEMO.md` and `docs/DEMO_DEPLOYMENT.md`.
- `deploy/demo/install-demo-server.sh` and `update-demo-server.sh`: install and update a demo server with the staging runbook's own steps; updates roll back by themselves if the new release is not ready (#27).
- `scripts/verify_public_demo.py`: checks a running demo from the outside (TLS, redirects, headers, cookies, private files, role limits) (#27).
- `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `THIRD_PARTY_NOTICES.md`, issue and pull-request templates, and README screenshots (#27).

### Changed
- Rate-limited requests are answered with a plain-text explanation and `Retry-After: 60`, instead of the generic "Too Many Requests" page (#27).

### Fixed
- Accessibility: the back-arrow links on the ticket, new-ticket, audit-log
  and new-account pages have accessible names; the "Add a Note" box has a
  label; the change-password page has a heading (#21).
- A standard user's dashboard list is headed "My Tickets" instead of "All
  Tickets"; the status, priority and SLA filters read "All statuses",
  "All priorities" and "All SLA statuses" instead of two identical "All"
  options. Filter values are unchanged, so existing links keep working (#23).

### Documentation
- Release notes, configuration reference, technician guide,
  troubleshooting guide, staging acceptance record and deployment handoff
  for rc2; README "At a Glance", quick local demonstration and local
  versus production comparison; operator checklist for switching on real
  email (#22).
- Release notes, release checklist and deployment-readiness report for
  1.0.0 (this change).

### Not included
- #20 (minimum password length 8) and #19 (redis-py 8.2.0) were merged on
  2026-11-30 and reverted before release (#24): 8 characters without MFA
  does not follow NIST SP 800-63B-4, and redis-py 8.2.0 cannot be
  installed with Flask-Limiter 4.1.1. The minimum stays 16 characters.

## [1.0.0-rc2] - 2026-11-29

Tag `v1.0.0-rc2`, commit `4d096be`. Makes the Ubuntu 24.04 deployment work
under systemd; no application behaviour changes. Details:
[docs/RELEASE_NOTES_1.0.0-rc2.md](docs/RELEASE_NOTES_1.0.0-rc2.md).

### Added
- Staging runbook for a fresh Ubuntu 24.04 server, run as root on a
  disposable VM by a new CI workflow (46 checks).
- `requirements.lock` with hashes; Python 3.13 via a checksum-verified `uv`.
- `deploy/scripts/helpdesk-admin`: operator commands through `systemd-run`
  with `LoadCredential=`.

### Fixed
- Redis refused the shipped ACL file (comments are not allowed in it).
- Every production unit refused its own systemd credentials (the private
  secret-file check now reads the file's ACL).

## [1.0.0-rc1] - 2026-11-28

Tag `v1.0.0-rc1`, commit `7ec6ae2`. First release candidate; it cannot run
under systemd as shipped (fixed in rc2). Details:
[docs/RELEASE_NOTES_1.0.0-rc1.md](docs/RELEASE_NOTES_1.0.0-rc1.md).

### Added
- Tickets with comments, assignment to staff, status workflow, activity
  history, search, filters, pagination and CSV export.
- Response SLA tracking and an SLA monitoring dashboard.
- Database-backed accounts with roles, administrator account management,
  forced password changes, password recovery, password policy with a
  breached-password blocklist, and an append-only audit log.
- Email notifications through a transactional queue and a supervised
  worker (simulated locally or SMTP).
- Production operation: Gunicorn behind Caddy, Redis-backed rate limits,
  health and readiness endpoints, encrypted backups with restore drills,
  `ops-check` monitoring, systemd units.
- 17 browser tests and the release rehearsals (backup, production,
  reliability, mutation).
