#!/usr/bin/env bash
# The review copy of 1984 Bookstore on Azure (docs/azure-review.md). Run by whoever owns the subscription,
# signed in as themselves (az login); CI never runs it.
#
#   infra/azure/deploy.sh             plan: what would change in Azure; saved for --apply
#   infra/azure/deploy.sh --apply     carry out exactly that plan, then put the shop on the machine
#   infra/azure/deploy.sh --update    only the shop: build and start REF, keep the data
#   infra/azure/deploy.sh --data      replace the review copy's data with the local shop's (it is backed up first)
#   infra/azure/deploy.sh --check     does the public site answer as it should
#   infra/azure/deploy.sh --destroy   plan removing everything; --apply then removes it
#
# From the environment:
#   REF           the pushed commit, branch or tag to run (default: origin/main's commit)
#   OWNER_EMAIL   the first staff account (default: the last plan's, then git's user.email)
#   LOCAL         the local shop's compose project, whose database is the master dataset (default: bookstore)
#   DATA_DIR      holds book-inventory-digitized/, the cards' images and covers (default: the main checkout)
#   SSH_KEY       the private key to log in with (default: ~/.ssh/id_ed25519)
#   SSH_FROM      who may reach SSH, as CIDR (default: this machine's public address)
#   STATE_DIR     OpenTofu's state and the saved plan (default: ~/.local/state/1984-bookstore/azure-dev)
set -euo pipefail

die() { echo "deploy: $*" >&2; exit 1; }
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
mode="${1:-plan}"
mode="${mode#--}"
case "$mode" in
  plan | apply | update | data | check | destroy) ;;
  *) sed -n '2,/^set /p' "${BASH_SOURCE[0]}" | sed -n 's/^# \{0,1\}//p'; exit 2 ;;
esac

REPO=https://github.com/bash-365/1984-bookstore
DATA_DIR="${DATA_DIR:-$(dirname "$(git -C "$here" rev-parse --path-format=absolute --git-common-dir)")}"
LOCAL="${LOCAL:-bookstore}"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/id_ed25519}"
STATE_DIR="${STATE_DIR:-$HOME/.local/state/1984-bookstore/azure-dev}"
if [[ "$mode" == apply && -s "$STATE_DIR/ref" ]]; then REF="${REF:-$(cat "$STATE_DIR/ref")}"; fi   # the commit the plan named
if [[ -s "$STATE_DIR/owner" ]]; then OWNER_EMAIL="${OWNER_EMAIL:-$(cat "$STATE_DIR/owner")}"; fi    # and its owner
OWNER_EMAIL="${OWNER_EMAIL:-$(git -C "$here" config user.email || true)}"
REF="${REF:-$(git -C "$here" rev-parse origin/main)}"
[[ "$REF" =~ ^[A-Za-z0-9._/-]+$ ]] || die "REF is not a commit, branch or tag: $REF"
[[ "$OWNER_EMAIL" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+$ ]] || die "set OWNER_EMAIL to the owner's address"
for tool in az tofu ssh rsync docker curl; do command -v "$tool" >/dev/null || die "$tool is required"; done
mkdir -p "$STATE_DIR"
chmod 700 "$STATE_DIR"
plan="$STATE_DIR/plan"

tofu_() { tofu -chdir="$here" "$@"; }

init() {
  ARM_SUBSCRIPTION_ID="$(az account show --query id -o tsv 2>/dev/null)" || die "not signed in to Azure; run: az login"
  export ARM_SUBSCRIPTION_ID
  tofu_ init -upgrade -reconfigure -input=false -backend-config="path=$STATE_DIR/terraform.tfstate" >/dev/null
}

make_plan() {
  local from="${SSH_FROM:-}"
  rm -f "$plan"
  if [[ -z "$from" ]]; then
    # Google's name servers answer this name with the address that asked.
    from="$(dig -4 +short TXT o-o.myaddr.l.google.com @ns1.google.com | tr -d '"' | head -1)"
    [[ "$from" =~ ^[0-9]+(\.[0-9]+){3}$ ]] || die "could not find this machine's public address; set SSH_FROM"
    from="$from/32"
  fi
  [[ -f "$SSH_KEY.pub" ]] || die "no public key at $SSH_KEY.pub; set SSH_KEY"
  tofu_ plan -input=false -out="$plan" -var "ssh_source=$from" \
    -var "ssh_public_key=$(awk 'NR == 1 { print $1 " " $2 }' "$SSH_KEY.pub")" "$@"
}

where() {
  address="$(tofu_ output -raw address 2>/dev/null)" || die "there is no machine yet; run $0, read the plan, then $0 --apply"
  host="$(tofu_ output -raw host)"
  login="$(tofu_ output -raw login)"
}

ssh_opts=(-i "$SSH_KEY" -o StrictHostKeyChecking=accept-new -o "UserKnownHostsFile=$STATE_DIR/known_hosts"
  -o ConnectTimeout=10 -o ServerAliveInterval=30)
# shellcheck disable=SC2029  # the paths are this script's own
remote() { ssh "${ssh_opts[@]}" "$login@$address" "$@"; }
send() { rsync -az --partial -e "ssh -i $SSH_KEY -o UserKnownHostsFile=$STATE_DIR/known_hosts" --rsync-path='sudo rsync' "$@"; }

# The master dataset is the local shop's database (`docker compose up`): one consistent dump of it, its uploaded
# files, and the counts the copy must match. Sessions stay behind.
snapshot() {
  local db="$LOCAL-db-1" out="$STATE_DIR/snapshot"
  docker exec "$db" pg_isready -q -U bookstore 2>/dev/null \
    || die "the local shop's database is not running; in the main checkout: docker compose up -d"
  mkdir -p "$out"
  docker exec -i "$db" psql -U bookstore -d bookstore -At < "$here/host/counts.sql" > "$out/expected"
  docker exec "$db" pg_dump -U bookstore -d bookstore -Fc --no-owner --exclude-table-data=django_session > "$out/shop.dump"
  docker exec "$LOCAL-app-1" tar -C /data -cf - media > "$out/media.tar"
  echo "== the local shop's data: $(tr '\n' ' ' < "$out/expected")"
}

put_shop() {
  local tries=0 app=/srv/1984-bookstore
  echo "== waiting for the machine (a new one installs Docker first)"
  until remote true </dev/null 2>/dev/null; do
    tries=$((tries + 1))
    [[ $tries -lt 30 ]] || die "no SSH answer from $address; if this machine's address changed, run $0 and --apply again"
    sleep 10
  done
  remote 'sudo cloud-init status --wait >/dev/null; docker --version && sudo mkdir -p /srv/1984-bookstore/seed /srv/1984-bookstore/cards' </dev/null \
    || die "the first boot did not finish; see: cloud-init status --long on the machine"
  send "$here/host/" "$login@$address:$app/"
  if [[ -s "$STATE_DIR/snapshot/shop.dump" ]]; then
    echo "== copying the data"
    send "$STATE_DIR/snapshot/" "$login@$address:$app/seed/"
    rm -r "$STATE_DIR/snapshot"
  fi
  if [[ -d "$DATA_DIR/book-inventory-digitized/pages" ]]; then
    echo "== copying the cards' images and covers (about 400 MB the first time)"
    send "$DATA_DIR/book-inventory-digitized/pages" "$DATA_DIR/book-inventory-digitized/covers" "$login@$address:$app/cards/"
  fi
  remote "sudo REPO='$REPO' REF='$REF' SITE_HOST='$host' OWNER_EMAIL='$OWNER_EMAIL' bash $app/host-up.sh" </dev/null
  touch "$STATE_DIR/loaded"   # later applies keep the data that is there
}

check() {
  local tries=0 failed=0 code want path password
  echo "== https://$host"
  until curl -fsS -m 10 "https://$host/readyz" >/dev/null 2>&1; do   # the first certificate takes a moment
    tries=$((tries + 1))
    [[ $tries -lt 18 ]] || die "https://$host/readyz does not answer; on the machine: docker logs 1984-bookstore-caddy-1"
    sleep 5
  done
  while read -r want path; do
    code="$(curl -s -m 15 -o /dev/null -w '%{http_code}' "https://$host$path")"
    if [[ "$code" == "$want" ]]; then echo "  ok   $code $path"; else echo "  FAIL $code (want $want) $path"; failed=1; fi
  done <<'PATHS'
200 /readyz
200 /version
401 /
401 /staff/
401 /covers/
401 /api/v1/books
PATHS
  password="$(remote 'sudo cat /srv/1984-bookstore/gate-password' </dev/null)"
  for path in / /books/ /accounts/login/; do
    code="$(curl -s -m 15 -o /dev/null -w '%{http_code}' -u "review:$password" "https://$host$path")"
    if [[ "$code" == 200 ]]; then echo "  ok   $code $path (with the review password)"; else echo "  FAIL $code $path (with the review password)"; failed=1; fi
  done
  curl -fsS -m 15 "https://$host/version"; echo
  return "$failed"
}

case "$mode" in
  plan)
    init
    make_plan
    echo "$REF" > "$STATE_DIR/ref"
    echo "$OWNER_EMAIL" > "$STATE_DIR/owner"
    echo
    echo "deploy: nothing was changed. The shop would run at commit $REF, with $OWNER_EMAIL as its owner."
    echo "deploy: to carry out exactly this plan: $0 --apply"
    ;;
  destroy)
    init
    make_plan -destroy
    echo
    echo "deploy: nothing was changed. This plan REMOVES the machine and everything stored on it."
    echo "deploy: to carry it out: $0 --apply"
    ;;
  apply)
    [[ -s "$plan" ]] || die "no saved plan; run $0 first and read it"
    newer="$(find "$here" -maxdepth 1 \( -name '*.tf' -o -name cloud-init.yml \) -newer "$plan" -print -quit)"
    [[ -z "$newer" ]] || die "$newer changed after the plan was made; run $0 again and read the new plan"
    init
    # Before anything is created: a first deploy without its data is no use.
    if ! tofu_ show -json "$plan" | grep -q '"actions":\["delete"\]' && [[ ! -f "$STATE_DIR/loaded" ]]; then snapshot; fi
    # The outside check's workspace needs this service switched on for the subscription (once; it costs nothing).
    if [[ "$(az provider show -n Microsoft.OperationalInsights --query registrationState -o tsv)" != Registered ]]; then
      echo "== registering Microsoft.OperationalInsights"
      az provider register -n Microsoft.OperationalInsights --wait
    fi
    tofu_ apply -input=false "$plan"
    rm -f "$plan"
    if [[ -z "$(tofu_ state list)" ]]; then rm -f "$STATE_DIR/loaded"; echo "deploy: everything is removed"; exit 0; fi
    where
    put_shop
    check
    ;;
  update) init; where; put_shop; check ;;
  data) init; where; snapshot; put_shop; check ;;
  check) init; where; check ;;
esac
