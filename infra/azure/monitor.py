#!/usr/bin/env python3
"""The review copy at a glance: is it healthy, who is using it, what does it cost (docs/azure-review.md).
Read-only: it changes nothing in Azure or on the machine. Standard library only.

    infra/azure/monitor.py                      # all three
    infra/azure/monitor.py health               # or activity, or costs
    infra/azure/monitor.py activity --days 30
    infra/azure/monitor.py --json               # for another tool

Exits 1 when something is wrong and 0 otherwise (a warning is not a failure). Needs `az login`; health and
activity also need SSH, which answers only the address the last plan was made from.
"""

from __future__ import annotations

import argparse
import calendar
import json
import os
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE_DIR = Path(os.environ.get("STATE_DIR") or Path.home() / ".local/state/1984-bookstore/azure-dev")
SSH_KEY = os.environ.get("SSH_KEY") or str(Path.home() / ".ssh/id_ed25519")
NAME = "bash365-bookstore-dev"
GROUP = f"rg-{NAME}"
SERVICES = ("app", "beat", "caddy", "db", "redis", "worker")
# List prices, West US 2, December 2026, in dollars an hour: B2s machine, 32 GB disk, address, alerts and checks.
# They stand in for the days Azure has not billed yet, which is up to two.
HOURLY = 0.0416 + 2.40 / 730 + 0.005 + 3.30 / 730
COST_CACHE_HOURS = 4   # Azure adds costs a few times a day, and refuses frequent questions
OK, WARN, FAIL = "ok", "warn", "FAIL"


class Unavailable(Exception):
    """A source that did not answer; the text says what to do."""


def az(*args: str) -> dict:
    try:
        done = subprocess.run(["az", *args, "-o", "json"], capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        raise Unavailable("the Azure CLI (az) is not installed") from None
    except subprocess.TimeoutExpired:
        raise Unavailable("Azure did not answer in a minute") from None
    if done.returncode:
        text = " ".join(done.stderr.split())
        raise Unavailable("not signed in to Azure; run: az login" if "az login" in text else text[-200:])
    return json.loads(done.stdout or "null")


def machine() -> dict:
    try:
        outputs = json.loads((STATE_DIR / "terraform.tfstate").read_text())["outputs"]
        return {key: outputs[key]["value"] for key in ("address", "host", "login")}
    except (OSError, KeyError, ValueError):
        raise Unavailable(f"there is no machine in {STATE_DIR}; see infra/azure/deploy.sh") from None


def probe(where: dict, days: int) -> dict:
    command = ["ssh", "-i", SSH_KEY, "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "StrictHostKeyChecking=yes",
               "-o", f"UserKnownHostsFile={STATE_DIR / 'known_hosts'}", f"{where['login']}@{where['address']}", f"sudo python3 - {days}"]
    try:
        done = subprocess.run(command, input=(HERE / "host/probe.py").read_text(), capture_output=True, text=True, timeout=90)
        return json.loads(done.stdout)
    except subprocess.TimeoutExpired:
        raise Unavailable("the machine did not finish answering in 90 seconds") from None
    except ValueError:
        reason = (done.stderr.strip().splitlines() or ["no answer"])[-1]
        raise Unavailable(f"SSH: {reason} (if this machine's address changed, plan and apply again)") from None


def public(host: str) -> dict:
    """The site as the internet sees it."""
    def get(path: str) -> tuple[int, float, bytes]:
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(f"https://{host}{path}", timeout=15) as answer:
                status, body = answer.status, answer.read()
        except urllib.error.HTTPError as error:
            status, body = error.code, error.read()
        except OSError:
            status, body = 0, b""
        return status, round((time.perf_counter() - started) * 1000), body

    out: dict = {"certificate_days": None}
    out["ready"], out["ms"], body = get("/readyz")
    try:
        out["checks"] = json.loads(body).get("checks", {})
    except ValueError:
        out["checks"] = {}
    out["door"] = {path: get(path)[0] for path in ("/", "/staff/", "/covers/", "/api/v1/books")}
    tls_only = ssl.create_default_context()
    tls_only.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        with socket.create_connection((host, 443), 10) as raw, tls_only.wrap_socket(raw, server_hostname=host) as tls:
            out["certificate_days"] = round((ssl.cert_time_to_seconds(tls.getpeercert()["notAfter"]) - time.time()) / 86400)
    except OSError:
        pass
    return out


def metrics(subscription: str) -> dict:
    vm = f"/subscriptions/{subscription}/resourceGroups/{GROUP}/providers/Microsoft.Compute/virtualMachines/vm-{NAME}"
    answer = az("monitor", "metrics", "list", "--resource", vm, "--interval", "PT5M", "--offset", "24h", "--metrics", "VmAvailabilityMetric",
                "CPU Credits Remaining", "Percentage CPU", "Available Memory Percentage", "--aggregation", "Average", "Minimum", "Maximum")
    created = datetime.fromisoformat(az("vm", "show", "--ids", vm, "--query", "timeCreated"))
    return summarize(answer, created)


def summarize(answer: dict, created: datetime) -> dict:
    """Each metric's range. Azure counts a machine as down while it is being made, so those minutes are left out."""
    out = {}
    for metric in answer["value"]:
        points = [p for series in metric["timeseries"] for p in series["data"] if p.get("average") is not None
                  and datetime.fromisoformat(p["timeStamp"]) > created + timedelta(minutes=15)]
        if points:
            out[metric["name"]["value"]] = {"min": min(p["minimum"] for p in points), "max": max(p["maximum"] for p in points),
                                            "avg": round(sum(p["average"] for p in points) / len(points), 1), "last": points[-1]["average"]}
    return out


def fetch_costs(subscription: str) -> dict:
    """This month's and last month's costs by day and service, kept for a few hours."""
    cache = STATE_DIR / "costs.json"
    kept = json.loads(cache.read_text()) if cache.exists() else None
    if kept and time.time() - kept["fetched"] < COST_CACHE_HOURS * 3600:
        return kept
    today = datetime.now(UTC).date()
    start = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    scope = f"/subscriptions/{subscription}/resourceGroups/{GROUP}"
    body = {"type": "ActualCost", "timeframe": "Custom", "timePeriod": {"from": f"{start}T00:00:00Z", "to": f"{today}T23:59:59Z"},
            "dataset": {"granularity": "Daily", "aggregation": {"cost": {"name": "Cost", "function": "Sum"}},
                        "grouping": [{"type": "Dimension", "name": "ServiceName"}]}}
    try:
        answer = az("rest", "--method", "post", "--body", json.dumps(body), "--url",
                    f"https://management.azure.com{scope}/providers/Microsoft.CostManagement/query?api-version=2023-11-01")["properties"]
        budget = az("consumption", "budget", "list", "-g", GROUP)
        created = az("vm", "show", "-g", GROUP, "-n", f"vm-{NAME}", "--query", "timeCreated")
    except Unavailable as error:
        if kept:
            return kept   # its age is printed
        if "Too Many Requests" in str(error) or "Too many requests" in str(error):
            raise Unavailable("Azure limits how often costs can be asked for; try again in a minute") from None
        raise
    at = {column["name"]: index for index, column in enumerate(answer["columns"])}
    out = {"fetched": time.time(), "created": created, "budget": float(budget[0]["amount"]) if budget else None,
           "rows": [{"day": str(row[at["UsageDate"]]), "service": row[at["ServiceName"]], "cost": row[at["Cost"]],
                     "currency": row[at["Currency"]]} for row in answer["rows"]]}
    cache.write_text(json.dumps(out))
    return out


def judge_costs(costs: dict, now: datetime, ask: dict | None = None) -> dict:
    """What is billed, plus list prices for the hours not billed yet and the rest of the month."""
    month = now.strftime("%Y%m")
    rows = [row for row in costs["rows"] if row["day"].startswith(month)]
    services: dict[str, float] = {}
    for row in rows:
        services[row["service"]] = services.get(row["service"], 0) + row["cost"]
    billed = sum(services.values())
    first = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = first + timedelta(days=calendar.monthrange(now.year, now.month)[1])
    from_ = max(first, datetime.fromisoformat(costs["created"]))
    if rows:   # the last billed day is usually part of a day: count it as whole rather than twice
        from_ = max(from_, datetime.strptime(max(row["day"] for row in rows), "%Y%m%d").replace(tzinfo=UTC) + timedelta(days=1))
    hours = lambda until: max(0.0, (until - from_).total_seconds() / 3600)   # noqa: E731
    out = {"billed": round(billed, 2), "unbilled_estimate": round(hours(now) * HOURLY, 2), "month_estimate": round(billed + hours(end) * HOURLY, 2),
           "last_month": round(sum(row["cost"] for row in costs["rows"] if not row["day"].startswith(month)), 2),
           "budget": costs["budget"], "currency": costs["rows"][0]["currency"] if costs["rows"] else "USD",
           "services": dict(sorted(((k, round(v, 2)) for k, v in services.items()), key=lambda item: -item[1])),
           "days": {}, "age_hours": round((now.timestamp() - costs["fetched"]) / 3600, 1), "full_month": round(HOURLY * 730, 2), "ask": ask}
    for row in rows:
        out["days"][row["day"]] = round(out["days"].get(row["day"], 0) + row["cost"], 2)
    spent, budget = out["billed"] + out["unbilled_estimate"], costs["budget"]
    if budget is None:
        out["finding"] = [WARN, "there is no budget, so nothing warns about spending"]
    elif spent > budget:
        out["finding"] = [FAIL, f"${spent:.2f} is over the ${budget:.0f} budget"]
    elif out["month_estimate"] > budget:
        out["finding"] = [WARN, f"on course for ${out['month_estimate']:.2f}, over the ${budget:.0f} budget"]
    else:
        out["finding"] = [OK, f"on course for ${out['month_estimate']:.2f} of the ${budget:.0f} budget"]
    return out


def judge_health(site: dict | None, host: dict | None, vm: dict | None) -> list[list[str]]:
    """Every check as [level, what]. A source that did not answer is reported by the caller."""
    found: list[list[str]] = []
    add = lambda level, text: found.append([level, text])   # noqa: E731
    if site:
        bad = [f"{name}: {state}" for name, state in site["checks"].items() if state != "ok"]
        add(OK if site["ready"] == 200 else FAIL, f"site ready in {site['ms']} ms (database, migrations, cache)" if site["ready"] == 200
            else f"site is not ready: {site['ready'] or 'no answer'} {', '.join(bad)}".rstrip())
        open_ = [f"{path} answers {code}" for path, code in site["door"].items() if code != 401]
        add(FAIL if open_ else OK, "; ".join(open_) + ", not 401" if open_ else "the front door asks for a password")
        left = site["certificate_days"]
        if left is None:
            add(FAIL, "the TLS certificate is not valid")
        else:   # Caddy renews with 30 days left
            add(FAIL if left < 7 else WARN if left < 21 else OK, f"TLS certificate: {left} days left")
    if host:
        services = {c["service"]: c for c in host["containers"]}
        wrong = [f"{name} {services[name]['health'] or services[name]['state'] if name in services else 'missing'}" for name in SERVICES
                 if name not in services or services[name]["state"] != "running" or services[name]["health"] == "unhealthy"]
        if services.get("migrate", {}).get("exit"):
            wrong.append("migrate failed")
        add(FAIL if wrong else OK, "containers: " + (", ".join(wrong) if wrong else f"all {len(SERVICES)} running"))
        shaky = [f"{c['service']} {c['restarts']}x{' (out of memory)' if c['oom'] else ''}" for c in host["containers"] if c["restarts"] or c["oom"]]
        if shaky:
            add(WARN, "restarted: " + ", ".join(shaky))
        age = host["beat_age_s"]
        add(FAIL if age is None or age > 900 else OK, "scheduled tasks: " + ("no sign of them" if age is None else f"last sent within {max(1, round(age / 60))} min"))
        queue = host["queue"]
        add(FAIL if queue is None else WARN if queue > 100 else OK, "task queue does not answer" if queue is None else f"task queue: {queue} waiting")
        if host["shop"] is None:
            add(FAIL, "the shop's database does not answer")
        elif host["shop"]["staff_without_authenticator"]:
            add(WARN, f"{host['shop']['staff_without_authenticator']} staff account(s) have no authenticator app yet")
        used = host["disk"]["used_pct"]
        add(FAIL if used > 90 else WARN if used > 75 else OK, f"disk: {used:.0f}% used, {host['disk']['free_gb']} GB free")
        free = host["memory"]["available_pct"]
        add(FAIL if free < 5 else WARN if free < 15 else OK, f"memory: {free:.0f}% available, {host['memory']['swap_used_mb']} MB of swap used")
        add(WARN if host["load"][2] > 2 * host["cpus"] else OK, f"load: {host['load'][2]} over 15 min on {host['cpus']} CPUs")
        if host["reboot_required"]:
            add(WARN, "a security update is waiting for a restart")
        if host["requests"] is None:
            add(WARN, "the app's request log cannot be read")
        elif host["requests"]["errors"]:
            add(WARN, "server errors: " + ", ".join(f"{what} ({n})" for what, n in host["requests"]["errors"]))
    if vm:
        if up := vm.get("VmAvailabilityMetric"):
            add(FAIL if up["last"] < 1 else WARN if up["min"] < 1 else OK, "machine: " + ("down" if up["last"] < 1 else "was down in the last 24 h" if up["min"] < 1 else "no outage in the last 24 h"))
        if (credits := vm.get("CPU Credits Remaining")) and (cpu := vm.get("Percentage CPU")):
            add(WARN if credits["last"] < 30 else OK, f"CPU: {cpu['avg']:.0f}% average, {cpu['max']:.0f}% peak; {credits['last']:.0f} burst credits left")
    return found


def show_activity(host: dict, days: int) -> None:
    log, shop = host["requests"], host["shop"]
    if log:
        print(f"  Visits (days in UTC; the app's log starts {when(log['from'])})")
        for day, count in log["days"].items():
            print(f"    {day}  {count.get('pages', 0):>5} pages  {count.get('api', 0):>5} API calls  {count.get('errors', 0):>3} server errors")
        if log["p95_ms"] is not None:
            print(f"    95% answered within {log['p95_ms']:.0f} ms ({log['count']} requests)")
        if log["pages"]:
            print("  Most opened:  " + ", ".join(f"{path} ({n})" for path, n in log["pages"]))
    if shop:
        print(f"  Changes in {days} days:  " + (", ".join(f"{k['kind']} ({k['n']})" for k in shop["kinds"]) or "none"))
        for person in shop["people"]:
            print(f"    {person['email']}: {person['n']}, last {when(person['last'])}")
        print("  Signed in:  " + (", ".join(f"{s['email']} ({when(s['last'])})" for s in shop["signins"]) or "nobody"))
        if host["loaded"] and shop["here"]["n"]:
            print(f"  ! {shop['here']['n']} change(s) exist only on this copy, made since its data was taken ({when(host['loaded'])}).")
            print("    deploy.sh --data would replace them.")


def show_costs(costs: dict) -> None:
    unit = "" if costs["currency"] == "USD" else f" {costs['currency']}"
    print(f"  [{costs['finding'][0]:<4}] {costs['finding'][1]}")
    print(f"  Billed this month:     ${costs['billed']:.2f}{unit}  (asked {costs['age_hours']} h ago; Azure bills a day or two late)")
    print(f"  Not billed yet:       ~${costs['unbilled_estimate']:.2f}  (estimate, list prices)")
    print(f"  This month in all:    ~${costs['month_estimate']:.2f}  (estimate); a full month is about ${costs['full_month']:.2f}")
    if costs["last_month"]:
        print(f"  Last month:            ${costs['last_month']:.2f}{unit}")
    for service, cost in costs["services"].items():
        print(f"    {service:<24} ${cost:.2f}")
    if costs["days"]:
        print("  By day:  " + "  ".join(f"{day[4:6]}-{day[6:]} ${cost:.2f}" for day, cost in list(costs["days"].items())[-7:]))
    if costs["ask"]:
        print(f"  Ask (AI, API-equivalent estimate): {costs['ask']['requests']} questions, ${costs['ask']['cents'] / 100:.2f}")


def when(stamp: str | None) -> str:
    return datetime.fromisoformat(stamp).astimezone().strftime("%b %d %H:%M") if stamp else "never"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("what", nargs="?", choices=("all", "health", "activity", "costs"), default="all")
    parser.add_argument("--days", type=int, default=7, choices=range(1, 91), metavar="1-90", help="how far back activity goes (default 7)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    want = {"health", "activity", "costs"} if args.what == "all" else {args.what}

    problems: list[list[str]] = []
    try:
        where = machine()
    except Unavailable as error:
        print(f"monitor: {error}", file=sys.stderr)
        return 1

    def azure(ask):
        return ask(az("account", "show")["id"])

    jobs = {}
    with ThreadPoolExecutor() as pool:
        if want & {"health", "activity"}:
            jobs["the machine"] = pool.submit(probe, where, args.days)
        if "health" in want:
            jobs["the site"] = pool.submit(public, where["host"])
            jobs["Azure's metrics"] = pool.submit(azure, metrics)
        if "costs" in want:
            jobs["Azure's costs"] = pool.submit(azure, fetch_costs)
    got: dict = {}
    for name, job in jobs.items():
        try:
            got[name] = job.result()
        except Unavailable as error:   # not known is not healthy
            problems.append([FAIL, f"{name}: {error}"])
    host = got.get("the machine")

    report: dict = {"at": datetime.now(UTC).isoformat(), "site": f"https://{where['host']}", "problems": problems}
    if "health" in want:
        report["health"] = judge_health(got.get("the site"), host, got.get("Azure's metrics"))
    if "activity" in want and host:
        report["activity"] = {key: host[key] for key in ("requests", "shop", "loaded")}
    if got.get("Azure's costs"):
        report["costs"] = judge_costs(got["Azure's costs"], datetime.now(UTC), (host or {}).get("shop") and host["shop"]["ask"])
    levels = [level for level, _ in problems + report.get("health", [])] + ([report["costs"]["finding"][0]] if "costs" in report else [])

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"{report['site']}  {datetime.now():%Y-%m-%d %H:%M}")
        for level, text in problems:
            print(f"  [{level:<4}] {text}")
        if "health" in report:
            print("\nHealth")
            for level, text in report["health"]:
                print(f"  [{level:<4}] {text}")
        if "activity" in report:
            print("\nActivity")
            show_activity(host, args.days)
        if "costs" in report:
            print("\nCosts")
            show_costs(report["costs"])
    return 1 if FAIL in levels else 0


if __name__ == "__main__":
    sys.exit(main())
