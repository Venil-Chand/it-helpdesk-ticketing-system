# Hosting the public demo

How to run the public demonstration ([PUBLIC_DEMO.md](PUBLIC_DEMO.md)) on one small Ubuntu 24.04 server. It reuses the tested [STAGING_RUNBOOK.md](STAGING_RUNBOOK.md) almost unchanged. CI runs that runbook as root on a fresh Ubuntu VM for every release. This page lists only the differences.

The demo server is **separate from any real helpdesk**: its own server, hostname, database, secret key, Redis password and backup key. Never copy an existing `.env`, `helpdesk.db`, credentials folder or backup key to it.

## What you need

| | Minimum | Notes |
|---|---|---|
| Server | 1 vCPU, 1 GB RAM (plus 1 GB swap), 25 GB SSD, Ubuntu 24.04 LTS, **x86-64 or ARM64** | Uses about 300 MB RAM: 2 Gunicorn workers, Redis, the notification worker and Caddy. CI installs the demo on both architectures for every change |
| Hostname | A DNS name you control, for example `helpdesk-demo.<your-domain>`, or a free DuckDNS name | `A` (and `AAAA` if IPv6) record pointing at the server. Use a dedicated name: the demo sends HSTS (see the runbook's *HSTS* section) |
| Firewall | Inbound 22 (from your own address only), 80 and 443 | Port 80 is needed for Let's Encrypt and the redirect to HTTPS. Redis and Gunicorn listen on the server only |
| Certificate | Let's Encrypt, automatic through Caddy (`TLS_MODE=acme`) | Free. Needs a contact email address |
| Uptime monitor | Any external HTTP check of `https://<host>/healthz` | Free options in *Hosting it for NZ$0* below |

No SMTP account and no off-server backup storage are needed (see *Backups* below). For a deployment with **no recurring cost**, see the next section.

## Hosting it for NZ$0: Oracle Cloud Always Free (ARM64) and DuckDNS

Facts below are as of 2026-12-01, from Oracle's [Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm), [Free Tier](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier.htm) and [regions](https://docs.oracle.com/en-us/iaas/Content/General/Concepts/regions.htm) pages. Check them again before relying on them, because Oracle changes these allowances.

| | Always Free allowance | What the demo uses |
|---|---|---|
| Arm compute (VM.Standard.A1.Flex, Ampere) | 1,500 OCPU-hours and 9,000 GB-hours a month in total, equal to **2 OCPUs and 12 GB** | One VM with **1 OCPU and 6 GB**, Ubuntu 24.04 (ARM64) |
| Block storage | 200 GB in total, boot volumes included (about 47–50 GB minimum per boot volume); 5 volume backups | One boot volume (default size); at most 1–2 manual backups |
| Outbound data | 10 TB a month | A few GB at most |
| Monitoring and notifications | 500 million monitoring data points; 1,000 notification emails a month | Optional alarm emails |
| Region | Always Free compute only in the account's **home region**, chosen once at sign-up | Australia East (Sydney) `ap-sydney-1` is the closest; Oracle has no New Zealand region. Melbourne is the other option |

Before you choose Oracle, know these conditions:

- **A card at sign-up.** Oracle asks most people for a mobile number and a credit card to verify identity. It may place a temporary authorisation hold, and it charges nothing unless the account is upgraded. You type the card into Oracle's own sign-up page; it is never given to this project or to anyone helping you.
- **Free trial credits.** For the first 30 days, the account also has US$300 of trial credits. Create only resources marked **"Always Free-eligible"**. Anything else would use the trial credits and be reclaimed when the trial ends. Never upgrade the account to Pay As You Go if you want to stay at NZ$0.
- **Over-allowance A1 instances are deleted.** If the tenancy has more A1 instances than the free allowance when the trial ends, Oracle disables all of them and deletes them after 30 days. Keep the A1 total at or below 2 OCPUs and 12 GB.
- **Idle instances may be reclaimed.** Oracle may reclaim an Always Free instance that is idle for 7 days, defined as CPU (95th percentile), network *and* memory (A1 only) all below 20%. A quiet demo on a 6 GB instance will usually meet all three, because the stack uses well under 1.2 GB. The documentation does not say whether "reclaimed" means stopped or deleted. The demo is built to be rebuilt in about 20 minutes (see *Recovery*), and a smaller memory size that the stack actually uses (for example 2 GB) would make the instance count as in use; that is a sizing choice, not a way round the rule. The project does not run artificial load to avoid it.
- **Capacity.** Oracle may answer "out of host capacity" for A1 in a busy region; its advice is to try another availability domain or try again later.

**DuckDNS** gives a free subdomain such as `<name>.duckdns.org`. You sign in at [duckdns.org](https://www.duckdns.org) with an existing GitHub, Google, Reddit or X account, create the name, and set its IPv4 address to the instance's public IP. Caddy then gets a free Let's Encrypt certificate for it over port 80. `duckdns.org` is on the Public Suffix List, so certificate limits apply to your subdomain alone. The DuckDNS token is a secret and is not needed on the server: the IP is set once in the DuckDNS page, and changed there again only if the instance is recreated.

### Oracle Cloud steps

These are done by the account owner in the Oracle Cloud console.

1. **Sign up** at [oracle.com/cloud/free](https://www.oracle.com/cloud/free/) and choose the **home region Australia East (Sydney)**. It cannot be changed later.
2. **Network:** *Networking → Virtual cloud networks → Start VCN Wizard → "Create VCN with Internet Connectivity"*. In the public subnet's default **security list**, add ingress rules:
   - TCP 80 from `0.0.0.0/0`
   - TCP 443 from `0.0.0.0/0`
   - Keep TCP 22, ideally narrowed to your own address.
3. **Instance:** *Compute → Instances → Create instance*:
   - image **Canonical Ubuntu 24.04** (the aarch64 build), shape **VM.Standard.A1.Flex** with **1 OCPU and 6 GB**, marked *Always Free-eligible*
   - the public subnet, with "Assign a public IPv4 address" on
   - your SSH public key pasted in
   - default boot volume, no paid options
4. **Note** the instance's **public IP**, and set it as the DuckDNS name's IPv4 address.
5. **Install** as the `ubuntu` user over SSH, using the scripted install above (`sudo bash …/install-demo-server.sh`). Set `STAGING_HOST=<name>.duckdns.org` and `PUBLIC_IP=<the public IP>` in the vars file: Oracle translates the public address, so the server itself only sees its private one.

Oracle's Ubuntu images come with their own iptables firewall that allows SSH and rejects everything else. The install script detects it and allows 80 and 443 before that reject rule (saved with `netfilter-persistent`), instead of adding ufw on top. The VCN security list (step 2) is a second, separate firewall in front of the instance; both must allow 80 and 443.

### Free monitoring, backup and recovery

- **Uptime:** the [`demo-uptime`](../.github/workflows/demo-uptime.yml) GitHub Actions workflow is free for public repositories. When the repository variable `DEMO_URL` is set, it checks `/healthz` every three hours and runs the outside verifier once a day; a failed run emails the repository owner. GitHub pauses scheduled workflows after 60 days without repository activity. A free external monitor (for example UptimeRobot's free plan) is a second option. Optionally, an Oracle Monitoring alarm with an email Notification (free within the allowances) reports a stopped instance.
- **Backup:** there is still nothing to restore, because the data is code and visitors' copies are disposable. After a successful install, one **manual boot-volume backup** (free within the 5 volume backups) keeps a configured server image outside the instance. Do **not** attach an automatic backup policy, because its backups would exceed the free 5.
- **Recovery:** if Oracle reclaims or loses the instance, either restore the boot-volume backup into a new instance, or create a new instance and run the install again (about 20 minutes, all secrets new). Then set the new public IP in DuckDNS.

### If Oracle cannot provide a free VM: Render (evaluated, not set up)

[Render's free web services](https://render.com/docs/free) need no server and can run the demo, with real limits:

| Render free limit (from Render's docs, 2026-12-01) | Effect on the demo |
|---|---|
| Spins down after 15 minutes without traffic; the next request takes about one minute to wake it | The first visitor after a quiet spell waits about a minute |
| Ephemeral filesystem, no persistent disk; changes are "lost every time the service redeploys, restarts, or spins down" | Visitors' private copies vanish when it sleeps or restarts, and they are asked to start again. The shared database is recreated at start-up. Acceptable for a demo; never for real data |
| 750 free instance hours a month per workspace; free services are suspended when they run out | Enough for one always-awake service (about 744 hours in a 31-day month) |
| Free Key Value (Redis) does not persist, and the app accepts plain `redis://` only on the same machine | Run one Gunicorn worker with in-memory rate limits instead (`RATELIMIT_STORAGE_URI=memory://`, `RATELIMIT_SINGLE_PROCESS=1`) |
| No free background worker or cron job | Not needed: the demo removes expired copies whenever someone starts a demo, and notifications stay simulated |
| A free `*.onrender.com` HTTPS address | No DuckDNS needed |
| Render's docs do not say a payment method is required; without one, using up the bandwidth allowance suspends the free services instead of billing | Stays at NZ$0 |

Before Render could be used, two things need building and testing: a `render.yaml` with a start command that runs `init-db` before Gunicorn, and the trusted-proxy settings for Render's load balancer (`TRUSTED_PROXY_IPS`). They are not built yet, because Oracle is the preferred host.

## Install: the scripted way

[`deploy/demo/install-demo-server.sh`](../deploy/demo/install-demo-server.sh) does everything in the next section in one go:

- the base-system settings of runbook phase 1: keys-only SSH, the firewall, automatic security updates and swap
- then **the runbook's own marked steps**, the same blocks CI runs, with the demo differences

It refuses to run on a server that already has a helpdesk, so it cannot turn a real installation into a demo. It also refuses if the hostname does not resolve to the server.

```bash
# as root on the new server (Ubuntu 24.04), with the DNS record already in place
git clone --depth 1 --branch <tag> \
    https://github.com/Venil-Chand/it-helpdesk-ticketing-system.git /root/helpdesk-src
install -m 0600 /root/helpdesk-src/deploy/demo/demo-server.vars.example /root/helpdesk-staging.vars
nano /root/helpdesk-staging.vars      # hostname, ACME email, tag and its commit
bash /root/helpdesk-src/deploy/demo/install-demo-server.sh
```

Updates use [`update-demo-server.sh`](../deploy/demo/update-demo-server.sh). It follows the runbook's *Updating to a new release* and switches back to the previous release by itself if the new one is not ready within 60 seconds, with the database as it was before the update. Readiness requires both the web endpoint and a running or paused heartbeat from the current notification worker PID. The comments at the top of each script give the exact commands.

## Install: follow the staging runbook, with these changes

Use the runbook's variable file with `STAGING_HOST=<demo hostname>`, `TLS_MODE=acme`, `ACME_EMAIL=<your address>`, and `RELEASE_TAG`/`RELEASE_COMMIT` of the reviewed release that contains demo mode.

| Runbook phase | For the demo |
|---|---|
| 0–6 | As written. In phase 1, allow SSH only from your own address |
| 7 Secrets and settings | As written (all secrets generated **on the server**). Then append the demo block and create the demo folder, see below |
| 8 Units and database | As written, but **do not run `setup_accounts.py`**: the demo has no password sign-in, so no administrator is created. Keep the backup key step |
| 9–11 | As written. With the demo on, `/readyz` still answers `ready` |
| 12 Off-server storage | **Skip.** The demo keeps nothing worth restoring (see *Backups*) |
| 13 Backups and monitoring | As written: the nightly backup of the (empty) shared database keeps `ops-check` meaningful. Also enable the demo sweep timer, see below |
| 14 Pilot accounts | **Skip** |

### Phase 7 addition: turn the demo on

```bash
. /root/helpdesk-staging.vars
grep -q '^HELPDESK_DEMO_MODE=' /etc/helpdesk/helpdesk.env || \
    grep -v '^#' "$REL/deploy/demo/helpdesk-demo.env.example" | grep . \
        >> /etc/helpdesk/helpdesk.env
install -d -o helpdesk -g helpdesk -m 0700 /var/lib/helpdesk/demo-sandboxes
grep -E '^(APP_ENV|TRUSTED_HOSTS|HELPDESK_DEMO_|NOTIFICATION_DELIVERY)' /etc/helpdesk/helpdesk.env
```

`APP_ENV` must stay `production`: the demo runs with every production protection.

### Phase 13 addition: the sweep timer

```bash
systemd-analyze verify /etc/systemd/system/helpdesk-demo-sweep.service \
    /etc/systemd/system/helpdesk-demo-sweep.timer
systemctl enable --now helpdesk-demo-sweep.timer
helpdesk-admin flask --app app demo-sweep
```

Expected: `Removed 0 expired demo copies; 0 active (limit 100).`

## Check it from outside

From your own computer, not the server:

```bash
python3 scripts/verify_public_demo.py https://<demo hostname>
```

The script uses only the Python standard library and checks:

- the certificate, the redirect from `http://`, HSTS and the other security headers, and the session cookie flags
- that `/readyz` and private files are not served
- that password sign-in is refused
- for each role: the private copy, the banner, the simulated inbox, the role limits, read-only administration, refused password changes, and deletion on logout

It creates at most three private copies and deletes them again. Add `--rate-limit` once to confirm the start limit (this uses up your address's allowance for a minute). Every check must say `PASS`.

Then open the site in a browser, try each role on a phone-sized window, and check the external uptime monitor shows the site as up.

## Operating it

| Task | How |
|---|---|
| Is it healthy? | External monitor on `/healthz`. On the server: `systemctl status helpdesk-web helpdesk-notifications redis-server caddy` and `helpdesk-admin flask --app app ops-check` |
| How busy is it? | `helpdesk-admin flask --app app demo-sweep` prints the number of active copies |
| Restart | `systemctl restart helpdesk-web` (copies on disk survive; visitors stay signed in) |
| Reboot | Every unit is enabled and starts by itself; check with the verification script afterwards |
| Logs | `journalctl -u helpdesk-web` (one JSON line per request, no secrets); Caddy: `/var/log/caddy/helpdesk-access.log` (query strings and Referer removed) |
| Demo full ("busy") | Logged as `Demo refused a start`. Lower `HELPDESK_DEMO_TTL_MINUTES` or raise `HELPDESK_DEMO_MAX_SANDBOXES`, then `systemctl restart helpdesk-web` |
| Update to a new release | `deploy/demo/update-demo-server.sh` (automatic rollback if not ready), or the runbook's *Updating to a new release* by hand |
| Roll back | Runbook section *Rolling back*: switch the `current` symlink back and restart. If the newer release changed the schema, the demo's shared database can simply be recreated empty: it holds no visitor data |
| Turn the demo off | Remove the `HELPDESK_DEMO_*` lines, `systemctl restart helpdesk-web`, `systemctl disable --now helpdesk-demo-sweep.timer`, delete `/var/lib/helpdesk/demo-sandboxes` |
| Take it down | Runbook section *Tearing staging down*, then delete the server and the DNS record |

## Backups

The demo deliberately has **nothing to restore**. The fictional data is part of the code, and visitors' copies are disposable by design and deleted within an hour. A rebuilt server is a complete recovery. What is worth keeping is outside the server: the runbook variable file (no secrets in it) and your DNS and provider settings. The secrets can be regenerated.

The nightly encrypted backup of the shared database (phase 13) still runs. It keeps the monitoring meaningful. It is not an off-site backup and is not described as one.

A real installation is different: follow [BACKUP_AND_RESTORE.md](BACKUP_AND_RESTORE.md) with off-server storage and a weekly restore drill.

## Security checklist before announcing the URL

- [ ] `verify_public_demo.py` shows every check `PASS` from outside
- [ ] SSH: keys only, no root login, port 22 open to your address only
- [ ] `ss -tlnp` shows only Caddy on 80/443 and sshd on 22 listening publicly; Gunicorn on 127.0.0.1:8000; Redis on a Unix socket only
- [ ] `/etc/helpdesk/credentials/*` are mode 0600 root, generated on the server, and never copied anywhere
- [ ] `NOTIFICATION_DELIVERY=local` (the demo refuses to start otherwise)
- [ ] Unattended security updates are on (`unattended-upgrades`)
- [ ] The provider's billing alert or spending cap is set
