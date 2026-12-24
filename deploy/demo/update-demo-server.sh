#!/bin/bash
# Update the PUBLIC DEMO server to a new release, and roll back by itself
# if the new release does not become healthy.
#
# Run as root, on the server, from a clone of the NEW release tag:
#
#   git clone --depth 1 --branch <new tag> \
#       https://github.com/Venil-Chand/it-helpdesk-ticketing-system.git /root/helpdesk-src-<new tag>
#   sed -i -e 's/^RELEASE_TAG=.*/RELEASE_TAG=<new tag>/' \
#          -e 's/^RELEASE_COMMIT=.*/RELEASE_COMMIT=<its 40-character commit>/' \
#          -e 's|^REL=.*|REL=/opt/helpdesk/releases/<its commit>|' /root/helpdesk-staging.vars
#   bash /root/helpdesk-src-<new tag>/deploy/demo/update-demo-server.sh
#
# It follows "Updating to a new release" in docs/STAGING_RUNBOOK.md: the new
# release is prepared next to the running one (the runbook's "release" step
# without its switch-over), then the service is stopped, migrated if needed,
# switched and started. If https://<host>/readyz is not ready within 60
# seconds, the previous release is switched back and restarted, with the
# database as it was before the update.
#
# The demo's shared database holds no visitor data, so a schema change never
# loses anything that matters; a real installation must follow the runbook.

set -euo pipefail

SRC=$(cd "$(dirname "$0")/../.." && pwd)
RUNBOOK=$SRC/docs/STAGING_RUNBOOK.md
VARS=/root/helpdesk-staging.vars

die() { echo "update-demo-server: $*" >&2; exit 1; }

[[ $EUID -eq 0 ]] || die "run as root"
[[ -f $VARS ]] || die "$VARS is missing"
grep -q '^HELPDESK_DEMO_MODE=1$' /etc/helpdesk/helpdesk.env \
    || die "this is not a public-demo server; follow the runbook instead"
# shellcheck disable=SC1090
. "$VARS"
[[ $REL == "/opt/helpdesk/releases/$RELEASE_COMMIT" ]] \
    || die "REL in $VARS must be /opt/helpdesk/releases/$RELEASE_COMMIT"
[[ $(git -C "$SRC" rev-parse HEAD) == "$RELEASE_COMMIT" ]] \
    || die "run this script from a clone of $RELEASE_TAG ($RELEASE_COMMIT)"

PREVIOUS=$(readlink -f /opt/helpdesk/current)
[[ $PREVIOUS != "$REL" ]] || die "$RELEASE_TAG is already the running release"
[[ ! -e $REL ]] || die "$REL already exists; remove it or pick another release"

# Type=simple can be active before its first heartbeat replaces STOPPED.
worker_ready() {
    local pid
    pid=$(systemctl show --property=MainPID --value helpdesk-notifications.service) || return 1
    [[ $pid =~ ^[1-9][0-9]*$ ]] || return 1
    helpdesk-admin python -c '
import sys
from notifications import heartbeat
status = heartbeat.read_status(heartbeat.heartbeat_path()) or {}
ready = (status.get("pid") == int(sys.argv[1])
         and status.get("state") in (heartbeat.RUNNING, heartbeat.PAUSED))
sys.exit(0 if ready else 1)
' "$pid"
}

healthy() {
    for _ in $(seq 1 12); do
        if curl -fsS --max-time 5 -H "Host: $STAGING_HOST" \
                -H 'X-Forwarded-Proto: https' http://127.0.0.1:8000/readyz \
                | grep -q '"status":"ready"' && worker_ready; then
            return 0
        fi
        sleep 5
    done
    return 1
}

switch_to() {
    ln -sfn "$1" /opt/helpdesk/current
    install -m 0755 -o root -g root "$1/deploy/scripts/helpdesk-admin" \
        /usr/local/sbin/helpdesk-admin
    install -m 0644 -o root -g root "$1"/deploy/systemd/helpdesk-* /etc/systemd/system/
    systemctl daemon-reload
}

# 1. Prepare the new release beside the running one (no switch yet)
echo "=== preparing $RELEASE_TAG in $REL"
python3 "$SRC/.github/scripts/runbook_steps.py" "$RUNBOOK" release \
    | grep -v -E '^(ln -sfn|install -m 0755 -o root -g root .*helpdesk-admin)' \
    > /root/helpdesk-release-step.sh
grep -q 'pip install' /root/helpdesk-release-step.sh || die "unexpected runbook release step"
bash -euo pipefail /root/helpdesk-release-step.sh
rm -f /root/helpdesk-release-step.sh

# 2. A verified backup, 3. stop, migrate if needed, switch, start
systemctl start helpdesk-backup
systemctl stop helpdesk-web helpdesk-notifications
# A database that cannot be migrated, or a release that cannot start, must
# lead to the health check and the rollback below, not end the script here
PRE_UPGRADE=/var/backups/helpdesk/pre-upgrade-$(date -u +%Y%m%dT%H%M%SZ).db
helpdesk-admin --release "$REL" flask --app app db-status \
    || helpdesk-admin --release "$REL" flask --app app init-db --backup-to "$PRE_UPGRADE" \
    || echo "=== the database could not be migrated for $RELEASE_TAG" >&2
switch_to "$REL"
systemctl start helpdesk-web helpdesk-notifications \
    || echo "=== $RELEASE_TAG did not start cleanly" >&2

# 4. Verify, or roll back
if healthy; then
    echo "=== $RELEASE_TAG is live; previous release kept at $PREVIOUS"
    helpdesk-admin flask --app app ops-check || [[ $? -eq 1 ]]
else
    echo "=== $RELEASE_TAG did not become ready: rolling back to $PREVIOUS" >&2
    journalctl -u helpdesk-web -n 30 --no-pager -o cat >&2 || true
    systemctl stop helpdesk-web helpdesk-notifications || true
    systemctl reset-failed helpdesk-web helpdesk-notifications 2>/dev/null || true
    switch_to "$PREVIOUS"
    # The previous release refuses a migrated database: put the copy back
    if [[ -f $PRE_UPGRADE ]]; then
        helpdesk-admin python -c 'import sqlite3, sys
sqlite3.connect(sys.argv[1]).backup(sqlite3.connect(sys.argv[2]))' \
            "$PRE_UPGRADE" /var/lib/helpdesk/helpdesk.db || true
    fi
    systemctl start helpdesk-web helpdesk-notifications || true
    if healthy; then
        echo "rolled back; the previous release is serving again" >&2
    else
        echo "ROLLBACK DID NOT BECOME READY: journalctl -u helpdesk-web" >&2
        exit 2
    fi
    exit 1
fi
