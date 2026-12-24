#!/bin/bash
# Install the PUBLIC DEMO on a new, dedicated Ubuntu 24.04 server
# (x86-64 or ARM64, for example an Oracle Cloud Always Free Ampere A1 VM).
#
# Run as root (sudo), on the server, from a clone of the release tag:
#
#   git clone --depth 1 --branch <tag> \
#       https://github.com/Venil-Chand/it-helpdesk-ticketing-system.git ~/helpdesk-src
#   sudo install -m 0600 ~/helpdesk-src/deploy/demo/demo-server.vars.example /root/helpdesk-staging.vars
#   sudo nano /root/helpdesk-staging.vars           # hostname, email, tag, commit (+ PUBLIC_IP)
#   sudo bash ~/helpdesk-src/deploy/demo/install-demo-server.sh
#
# What it does: the base-system settings of docs/STAGING_RUNBOOK.md phase 1,
# then the runbook's own automated steps (the same blocks CI runs on a fresh
# VM for every change), with the differences in docs/DEMO_DEPLOYMENT.md: the
# demo settings, no administrator account, no off-server storage, and the
# demo sweep timer. All secrets are generated here and never printed.
#
# It refuses to run on a server that already has a helpdesk installed, so it
# can never turn a real installation into a demo. Updates use
# update-demo-server.sh instead.
#
# DEMO_INSTALL_CI=1 is honoured only on a disposable GitHub-hosted runner
# (.github/scripts/demo-install-check.sh): it skips the base-system phase
# and the DNS check, and accepts TLS_MODE=internal.

set -euo pipefail

SRC=$(cd "$(dirname "$0")/../.." && pwd)
RUNBOOK=$SRC/docs/STAGING_RUNBOOK.md
VARS=/root/helpdesk-staging.vars

die() { echo "install-demo-server: $*" >&2; exit 1; }
step() { echo; echo "=== $* ==="; }
runbook() {
    step "runbook step: $1"
    bash -euo pipefail -c "$(python3 "$SRC/.github/scripts/runbook_steps.py" "$RUNBOOK" "$1")"
}

CI_MODE=0
if [[ ${DEMO_INSTALL_CI:-} == 1 ]]; then
    [[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted ]] \
        || die "DEMO_INSTALL_CI is only for disposable GitHub-hosted runners"
    CI_MODE=1
fi

# --- refuse anything but a fresh, dedicated server -------------------------
[[ $EUID -eq 0 ]] || die "run as root (sudo)"
grep -q '^VERSION_ID="24.04"' /etc/os-release || die "Ubuntu 24.04 is required"
case $(uname -m) in
    x86_64|aarch64) ;;
    *) die "unsupported processor $(uname -m): x86_64 or aarch64 (ARM64) only" ;;
esac
[[ -f $VARS ]] || die "create $VARS first (see deploy/demo/demo-server.vars.example)"
[[ ! -e /etc/helpdesk/helpdesk.env && ! -e /opt/helpdesk/current \
   && ! -e /var/lib/helpdesk/helpdesk.db ]] \
    || die "a helpdesk is already installed here; use update-demo-server.sh"

# shellcheck disable=SC1090
. "$VARS"
for name in STAGING_HOST TLS_MODE ACME_EMAIL REPO_URL RELEASE_TAG RELEASE_COMMIT; do
    [[ -n ${!name:-} ]] || die "$name is not set in $VARS"
done
if [[ $CI_MODE -eq 0 ]]; then
    [[ $TLS_MODE == acme ]] || die "the public demo needs TLS_MODE=acme"
fi
[[ $RELEASE_TAG != REPLACE* && ${#RELEASE_COMMIT} -eq 40 ]] \
    || die "set RELEASE_TAG and the 40-character RELEASE_COMMIT"
[[ $(git -C "$SRC" rev-parse HEAD) == "$RELEASE_COMMIT" ]] \
    || die "run this script from a clone of $RELEASE_TAG ($RELEASE_COMMIT)"
[[ -f $SRC/deploy/demo/helpdesk-demo.env.example ]] \
    || die "this release has no demo mode"

# The hostname must already point here, or Let's Encrypt cannot issue. On
# clouds that translate the public address (Oracle Cloud, AWS) the server
# only sees its private address, so the public one is given as PUBLIC_IP.
if [[ $CI_MODE -eq 0 ]]; then
    resolved=$(getent ahostsv4 "$STAGING_HOST" | awk 'NR == 1 { print $1 }') || true
    mine=$(ip -4 -o addr show scope global | awk '{ sub("/.*", "", $4); print $4 }')
    [[ -n $resolved ]] && { grep -qx "$resolved" <<< "$mine" \
                            || [[ $resolved == "${PUBLIC_IP:-}" ]]; } \
        || die "$STAGING_HOST resolves to '${resolved:-nothing}', not to this server" \
               "($(echo $mine)${PUBLIC_IP:+, PUBLIC_IP $PUBLIC_IP})"
fi

# --- phase 1: base system (docs/STAGING_RUNBOOK.md) -------------------------
open_firewall() {
    # Oracle Cloud's Ubuntu images ship their own iptables rules (saved in
    # /etc/iptables/rules.v4) that allow SSH and reject everything else.
    # There, HTTP and HTTPS are allowed just before that REJECT and saved,
    # instead of adding a second firewall manager (ufw) on top.
    if [[ -f /etc/iptables/rules.v4 ]] && command -v netfilter-persistent >/dev/null \
       && iptables -S INPUT | grep -q -- '-j REJECT'; then
        local reject
        reject=$(iptables -L INPUT --line-numbers -n | awk '$2 == "REJECT" { print $1; exit }')
        for port in 443 80; do
            iptables -C INPUT -p tcp -m state --state NEW --dport "$port" -j ACCEPT 2>/dev/null \
                || iptables -I INPUT "$reject" -p tcp -m state --state NEW --dport "$port" -j ACCEPT
        done
        netfilter-persistent save
        iptables -S INPUT
    else
        apt-get install -y -qq ufw
        ufw default deny incoming
        ufw default allow outgoing
        ufw limit 22/tcp
        ufw allow 80/tcp
        ufw allow 443/tcp
        ufw --force enable
    fi
}

if [[ $CI_MODE -eq 0 ]]; then
    step "base system"
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get -y -qq full-upgrade
    apt-get install -y -qq unattended-upgrades
    dpkg-reconfigure -f noninteractive unattended-upgrades

    # SSH: keys only. Root may not sign in when an ordinary account with sudo
    # ran this (Oracle's "ubuntu"); otherwise root keeps key-only access.
    root_login=prohibit-password
    [[ -n ${SUDO_USER:-} && $SUDO_USER != root ]] && root_login=no
    install -d -m 0755 /etc/ssh/sshd_config.d
    printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin %s\n' \
        "$root_login" > /etc/ssh/sshd_config.d/10-helpdesk-demo.conf
    sshd -t
    systemctl reload ssh

    # Firewall: SSH, HTTP (Let's Encrypt and the redirect), HTTPS
    open_firewall

    timedatectl set-ntp true
    mkdir -p /etc/systemd/journald.conf.d
    printf '[Journal]\nSystemMaxUse=1G\nMaxRetentionSec=30day\n' \
        > /etc/systemd/journald.conf.d/helpdesk.conf
    systemctl restart systemd-journald

    # 1 GB of swap on a server with less than 2 GB of memory
    memory_kb=$(awk '/^MemTotal:/ { print $2 }' /proc/meminfo)
    if [[ $(swapon --noheadings | wc -l) -eq 0 && $memory_kb -lt 2000000 ]]; then
        fallocate -l 1G /swapfile && chmod 0600 /swapfile
        mkswap -q /swapfile && swapon /swapfile
        grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
    fi
fi

# --- phases 2-7: the runbook's own steps ------------------------------------
for name in vars-fixed packages python accounts release redis secrets; do
    runbook "$name"
done
# shellcheck disable=SC1090
. "$VARS"

# --- demo settings (DEMO_DEPLOYMENT.md, phase 7 addition) --------------------
step "demo settings"
grep -v '^#' "$REL/deploy/demo/helpdesk-demo.env.example" | grep . \
    >> /etc/helpdesk/helpdesk.env
install -d -o helpdesk -g helpdesk -m 0700 /var/lib/helpdesk/demo-sandboxes
grep -E '^(APP_ENV|TRUSTED_HOSTS|HELPDESK_DEMO_|NOTIFICATION_DELIVERY)=' /etc/helpdesk/helpdesk.env

# --- phases 8-11: units, empty database (no administrator), web, HTTPS, worker
for name in units database web caddy worker; do
    runbook "$name"
done

# --- phase 13 without off-server storage, plus the demo sweep -------------
step "backups, monitoring and demo sweep"
systemd-analyze verify /etc/systemd/system/helpdesk-demo-sweep.service \
    /etc/systemd/system/helpdesk-demo-sweep.timer
systemctl start helpdesk-backup
systemctl start helpdesk-backup-drill
systemctl enable --now helpdesk-backup.timer helpdesk-backup-drill.timer \
    helpdesk-ops-check.timer helpdesk-demo-sweep.timer
helpdesk-admin flask --app app demo-sweep
helpdesk-admin flask --app app ops-check || [[ $? -eq 1 ]]

# --- the site answers over HTTPS --------------------------------------------
step "HTTPS check"
curl_tls=()
if [[ $TLS_MODE == internal ]]; then
    curl_tls=(--cacert /var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt)
fi
for attempt in $(seq 1 60); do
    if curl -fsS --max-time 10 "${curl_tls[@]}" "https://$STAGING_HOST/healthz" > /dev/null 2>&1; then
        echo "https://$STAGING_HOST/healthz answers with a trusted certificate"
        break
    fi
    [[ $attempt -eq 60 ]] && die "no trusted HTTPS after 5 minutes: journalctl -u caddy"
    sleep 5
done
systemctl is-active helpdesk-web helpdesk-notifications redis-server caddy

echo
echo "Done ($(uname -m)). From your own computer run:"
echo "  python3 scripts/verify_public_demo.py https://$STAGING_HOST"
