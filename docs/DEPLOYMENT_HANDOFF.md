# Deployment Handoff

What an administrator needs to take the helpdesk from "tested locally and
in CI" to a running pilot on a real Ubuntu 24.04 server. **No server has
been provisioned and nothing has been deployed.** The exact commands are in
[STAGING_RUNBOOK.md](STAGING_RUNBOOK.md); this page lists what must be
decided, provided and verified around them.

## 1. Where things stand

| Verified | Where | Evidence |
|---|---|---|
| Application, security controls, migrations, backups, notifications (simulated), failure behaviour | Developer workstation and CI | [STAGING_ACCEPTANCE_1.0.0-rc2.md](STAGING_ACCEPTANCE_1.0.0-rc2.md), [REHEARSALS.md](REHEARSALS.md) |
| The live stack (Gunicorn + Redis + worker) with the shipped Gunicorn and Redis configuration, in a browser | Isolated WSL staging, 127.0.0.1 only | same |
| Every runbook step as root, systemd units with their sandboxing and credentials, Redis ACL, backups to a mounted share, alert unit, rollback | Disposable GitHub-hosted Ubuntu 24.04 VM (`staging-runbook` workflow, 46/46) | CI |
| Caddyfile with real Caddy 2.11.9 in front of real Gunicorn (internal CA) | CI (14/14); locally 9/9 on loopback | CI, staging log |
| **A real server, DNS, a public certificate, firewall, off-server storage, alert destination, SMTP, a reboot, real users** | **Nowhere yet** | §4 below |

## 2. Decisions the owner must make first

| # | Decision | Notes |
|---|---|---|
| D1 | Approve and merge **PR #21** (accessibility fixes) and **PR #23** (dashboard wording), then tag a new candidate (`v1.0.0-rc3`) | rc2 has four accessibility defects and two misleading dashboard labels; both PRs change templates and tests only, no schema or settings. Deploying a tag, not a branch, is required by the runbook |
| D2 | **PR #20**: keep the 16-character minimum, or accept 8 characters without MFA | 8 deviates from NIST SP 800-63B-4 for password-only sign-in; see the PR. Reviewed 2026-11-30: correct and fully tested (CI green), but its larger blocklist (937,323 entries) uses about 94 MiB per web worker once a password is set, against about 12 MiB now. Independent of D1 |
| D3 | Dependabot PRs #18 (gunicorn 27) and #19 (redis-py 8) | Major versions: merge only with a full CI run and the lock regenerated. #19 **cannot be installed**: redis-py 8 is outside the range Flask-Limiter's `limits[redis]` accepts (CI: pip "ResolutionImpossible"); close it or wait for a compatible Flask-Limiter release |
| D4 | Hostname and certificate | Public Let's Encrypt name (default), or an internal CA |
| D5 | SMTP provider, sender address, and which notifications to send | Until then `NOTIFICATION_DELIVERY=local` (simulated). Switching on: [NOTIFICATIONS.md → operator checklist](NOTIFICATIONS.md#turning-on-real-email-delivery-operator-checklist) |
| D6 | SLA targets, business hours, data-retention periods (backups, journal, audit log) | Current SLA values are examples |
| D7 | Named people: server administrators, pilot administrator, holder of the offline backup key | Two people should be able to restore |

## 3. Infrastructure to provide

From [PRODUCTION_OPERATIONS.md §2 and §14](PRODUCTION_OPERATIONS.md#14-remaining-infrastructure-requirements):

1. One Ubuntu 24.04 LTS server (2 vCPU, 2 GB RAM, 20 GB disk is ample for a pilot) with SSH keys for named administrators.
2. A DNS name pointing at it; ports 80 and 443 open to users, 22 to administrators only.
3. Off-server storage on different hardware (NFS/SMB share or second disk) mounted at `/mnt/helpdesk-offsite`.
4. An alert destination for `/etc/helpdesk/alert-hook` (mail relay, chat webhook or pager).
5. An external uptime monitor polling `https://<host>/healthz`.
6. Time synchronisation (`timedatectl` shows `System clock synchronized: yes`): SLA deadlines and session expiry depend on the clock.
7. An offline, safe place for the backup key copy.

## 4. On the server: procedure and acceptance

1. Follow [STAGING_RUNBOOK.md](STAGING_RUNBOOK.md) phases 0–14 with the
   approved tag. Do **not** copy the staging or original databases; start
   with `init-db` and a new administrator (`setup_accounts.py` via
   `helpdesk-admin`).
2. Run the runbook's **Acceptance** checks A1–A15. Already covered
   elsewhere, so on the server you are confirming the environment, not
   the code:

| Check | Already verified | Still needed on the real server |
|---|---|---|
| A1 units start, A2 Redis ACL, A3 `helpdesk-admin` | CI VM | Same commands on the server |
| A4 HTTPS, redirect, HSTS | CI (internal CA), local Caddy | Public certificate; external TLS scan (SSL Labs / testssl.sh) |
| A5 only 22/80/443 reachable | Listening sockets only | `nmap -Pn -p-` from another machine |
| A6 `/readyz` 404 outside, 200 inside | CI | Same |
| A7 no secrets in logs | CI, local rehearsals | Same |
| A8 off-server backup | CI loop-mounted file system; local folder | Real share, including an unmounted-share failure that alerts |
| A9 drill and live restore | CI, local staging | Same |
| A10 alert reaches a person | Alert unit runs (CI) | Real destination; uptime monitor alerts when Caddy stops |
| A11 Redis stop, worker kill, **reboot** | Redis stop and worker kill (local staging, CI) | **Reboot**: everything returns unattended |
| A12 rollback | CI | Same |
| A13 UAT | — | [UAT_CHECKLIST.md](UAT_CHECKLIST.md) by the pilot administrator |
| A14 response times through TLS | Indicative figures from a workstation | On the target hardware |
| A15 offline key decrypts a backup | — | Key holder retrieves the copy and runs `backup-verify --key-file` |

3. Record the results and sign off in
   [STAGING_ACCEPTANCE_1.0.0-rc2.md](STAGING_ACCEPTANCE_1.0.0-rc2.md) §7
   (or its successor for the deployed tag).

## 5. Recommendations found during staging

| # | Finding | Recommendation |
|---|---|---|
| R1 | The staged web unit lacked a failure alert. The updated template triggers the existing alert hook on failure. | Install the updated web and alert units, reload systemd and retain external uptime monitoring for HTTP failures. |
| R2 | A notification worker killed outright is reported by `ops-check` only after its heartbeat is 20 minutes old | Acceptable with systemd's `Restart=on-failure`; keep the alert hook connected |
| R3 | No per-account lockout; limits are per client address | Acceptable for an internal pilot behind the firewall; revisit with MFA |
| R4 | No MFA | Required before any internet-facing production use, and a precondition for an 8-character minimum to meet NIST |
| R5 | Search treats `%` and `_` as wildcards | Wrap a search in double quotes for literal matching. Unquoted searches retain wildcard behaviour. |
| R6 | No independent security review | Commission one before production |

## 6. Rollback and recovery

* Release rollback: [STAGING_RUNBOOK.md → Rolling back](STAGING_RUNBOOK.md#rolling-back) (switch `current`, restart; the schema is unchanged between rc1, rc2 and the accessibility fix, so no database restore is needed for those).
* Database recovery: [BACKUP_AND_RESTORE.md](BACKUP_AND_RESTORE.md).
* Loss of the server: [DISASTER_RECOVERY.md](DISASTER_RECOVERY.md).
