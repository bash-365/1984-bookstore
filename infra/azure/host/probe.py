"""What the review machine knows about itself, as JSON. ``monitor.py`` sends this file over SSH and runs it as
root; nothing is installed and nothing is changed. Standard library only.

    sudo python3 - DAYS < probe.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta

APP = "/srv/1984-bookstore"
NAME = "1984-bookstore-{}-1"
ASSETS = ("/static/", "/covers/", "/favicon", "/version")   # not a person looking at a page


def run(*command: str, stdin: str | None = None, timeout: int = 40) -> str | None:
    """The command's output, or None when it fails: one broken part must not hide the others."""
    try:
        done = subprocess.run(command, input=stdin, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def requests(lines, since: datetime) -> dict:
    """The app's request log, counted. Paths only: the log has no visitor's address and no search terms."""
    days: dict[str, Counter] = {}
    pages, errors, durations, first = Counter(), Counter(), [], None
    for line in lines:
        try:
            entry = json.loads(line)
            at = datetime.fromisoformat(entry["ts"])
        except (ValueError, KeyError, TypeError):
            continue
        first = first or entry["ts"]
        if at < since or entry.get("logger") != "bookstore.request" or "status" not in entry:
            continue
        path, status = entry["path"], entry["status"]
        day = days.setdefault(at.strftime("%Y-%m-%d"), Counter())
        if status >= 500:
            day["errors"] += 1
            errors[f"{status} {entry['method']} {path}"] += 1
        if path.startswith(ASSETS):
            continue
        durations.append(entry.get("duration_ms", 0))
        if path.startswith("/api/"):
            day["api"] += 1
        elif entry["method"] == "GET" and status == 200:
            day["pages"] += 1
            pages[re.sub(r"/\d+(?=/|$)", "/#", path)] += 1
    durations.sort()
    return {"from": first, "days": {day: dict(count) for day, count in sorted(days.items())}, "pages": pages.most_common(8),
            "errors": errors.most_common(5), "count": len(durations),
            "p95_ms": durations[int(len(durations) * 0.95)] if durations else None}


SQL = """
select json_build_object(
  'kinds', (select coalesce(json_agg(k), '[]') from (select kind, count(*) n from events where at > now() - interval '{days} days' group by 1 order by 2 desc, 1 limit 12) k),
  'people', (select coalesce(json_agg(p), '[]') from (select u.email, count(*) n, max(e.at) last from events e join users u on u.id = e.actor_id where e.at > now() - interval '{days} days' group by 1 order by 2 desc limit 10) p),
  'here', (select json_build_object('n', count(*), 'last', max(at)) from events where at > to_timestamp({loaded})),
  'signins', (select coalesce(json_agg(s), '[]') from (select email, last_login last from users where last_login > now() - interval '{days} days' order by 2 desc limit 10) s),
  'staff_without_authenticator', (select count(*) from users u where is_staff and is_active and not exists (select 1 from mfa_authenticator m where m.user_id = u.id)),
  'ask', (select json_build_object('requests', requests, 'cents', cost_cents) from ask_usage where month = date_trunc('month', now())::date),
  'size', pg_database_size(current_database()))
"""


def main() -> None:
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 7
    now = datetime.now(UTC)
    out: dict = {"at": now.isoformat()}

    names = (run("docker", "ps", "-aq", "--filter", "name=^1984-bookstore-") or "").split()
    inspected = json.loads(run("docker", "inspect", *names) or "[]") if names else []
    out["containers"] = [{
        "service": c["Config"]["Labels"].get("com.docker.compose.service", c["Name"]), "state": c["State"]["Status"],
        "health": c["State"].get("Health", {}).get("Status"), "exit": c["State"]["ExitCode"], "restarts": c["RestartCount"],
        "oom": c["State"]["OOMKilled"], "started": c["State"]["StartedAt"]} for c in inspected]

    disk = os.statvfs("/")
    out["disk"] = {"used_pct": round(100 * (1 - disk.f_bavail / disk.f_blocks), 1), "free_gb": round(disk.f_bavail * disk.f_frsize / 1e9, 1)}
    with open("/proc/meminfo") as file:
        memory = {key: int(value.split()[0]) for key, value in (line.split(":") for line in file)}
    out["memory"] = {"available_pct": round(100 * memory["MemAvailable"] / memory["MemTotal"], 1),
                     "swap_used_mb": round((memory["SwapTotal"] - memory["SwapFree"]) / 1024)}
    out["load"] = [round(value, 2) for value in os.getloadavg()]
    out["cpus"] = os.cpu_count()
    out["reboot_required"] = os.path.exists("/var/run/reboot-required")

    queue = run("docker", "exec", NAME.format("redis"), "redis-cli", "llen", "celery")
    out["queue"] = int(queue) if queue and queue.strip().isdigit() else None
    # Beat writes its schedule every three minutes while it is sending tasks; its log says nothing either way.
    beat = run("docker", "exec", NAME.format("beat"), "sh", "-c", "stat -c %Y /tmp/celerybeat-schedule* | sort -n | tail -1")
    out["beat_age_s"] = round(now.timestamp() - int(beat)) if beat and beat.strip().isdigit() else None

    # The dump's own time: what happened after it exists only here.
    marker = f"{APP}/seed/expected"
    loaded = int(os.path.getmtime(marker)) if os.path.exists(marker) else 0
    out["loaded"] = datetime.fromtimestamp(loaded, UTC).isoformat() if loaded else None
    rows = run("docker", "exec", "-i", NAME.format("db"), "psql", "-U", "bookstore", "-d", "bookstore", "-qAt", "-v", "ON_ERROR_STOP=1",
               stdin=f"set default_transaction_read_only = on; set statement_timeout = '20s';{SQL.format(days=days, loaded=loaded)};")
    out["shop"] = json.loads(rows) if rows and rows.strip() else None

    since = now - timedelta(days=days)
    try:
        with subprocess.Popen(["docker", "logs", "--since", since.strftime("%Y-%m-%dT%H:%M:%SZ"), NAME.format("app")],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace") as log:
            out["requests"] = requests(log.stdout, since)
    except OSError:
        out["requests"] = None
    print(json.dumps(out))


if __name__ == "__main__":
    main()
