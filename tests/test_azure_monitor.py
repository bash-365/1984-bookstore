"""The review copy's monitor (infra/azure): what it makes of the answers. No network, SSH or Azure here."""

from __future__ import annotations

import copy
import importlib.util
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

AZURE = Path(__file__).parents[1] / "infra/azure"


def load(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


monitor, probe = load(AZURE / "monitor.py"), load(AZURE / "host/probe.py")

SITE = {"ready": 200, "ms": 90, "checks": {"db": "ok"}, "door": {"/": 401, "/staff/": 401}, "certificate_days": 80}
HOST = {
    "containers": [{"service": s, "state": "running", "health": None, "exit": 0, "restarts": 0, "oom": False} for s in monitor.SERVICES]
    + [{"service": "migrate", "state": "exited", "health": None, "exit": 0, "restarts": 0, "oom": False}],
    "disk": {"used_pct": 24.0, "free_gb": 24.5}, "memory": {"available_pct": 58.0, "swap_used_mb": 0}, "load": [0.1, 0.1, 0.1], "cpus": 2,
    "reboot_required": False, "queue": 0, "beat_age_s": 60, "shop": {"staff_without_authenticator": 0}, "requests": {"errors": []}}
VM = {"VmAvailabilityMetric": {"min": 1, "max": 1, "avg": 1, "last": 1}, "CPU Credits Remaining": {"min": 90, "max": 120, "avg": 100, "last": 116},
      "Percentage CPU": {"min": 1, "max": 50, "avg": 6, "last": 5}}


def test_a_healthy_copy_has_nothing_but_ok():
    assert {level for level, _ in monitor.judge_health(SITE, HOST, VM)} == {"ok"}


@pytest.mark.parametrize(("change", "level", "says"), [
    (lambda s, h, v: s.update(ready=503, checks={"db": "error"}), "FAIL", "db: error"),
    (lambda s, h, v: s.update(ready=0, checks={}), "FAIL", "no answer"),
    (lambda s, h, v: s["door"].update({"/staff/": 200}), "FAIL", "/staff/ answers 200"),
    (lambda s, h, v: s.update(certificate_days=None), "FAIL", "certificate"),
    (lambda s, h, v: s.update(certificate_days=10), "warn", "10 days"),
    (lambda s, h, v: h["containers"].pop(0), "FAIL", "app missing"),
    (lambda s, h, v: h["containers"][5].update(health="unhealthy"), "FAIL", "worker unhealthy"),
    (lambda s, h, v: h["containers"][6].update(exit=1), "FAIL", "migrate failed"),
    (lambda s, h, v: h["containers"][0].update(restarts=3, oom=True), "warn", "app 3x (out of memory)"),
    (lambda s, h, v: h.update(beat_age_s=4000), "FAIL", "scheduled tasks"),
    (lambda s, h, v: h.update(beat_age_s=None), "FAIL", "no sign"),
    (lambda s, h, v: h.update(queue=None), "FAIL", "queue"),
    (lambda s, h, v: h.update(shop=None), "FAIL", "database"),
    (lambda s, h, v: h["disk"].update(used_pct=95), "FAIL", "disk"),
    (lambda s, h, v: h["memory"].update(available_pct=10), "warn", "memory"),
    (lambda s, h, v: h["requests"].update(errors=[["500 GET /", 2]]), "warn", "500 GET / (2)"),
    (lambda s, h, v: v["VmAvailabilityMetric"].update(last=0), "FAIL", "down"),
    (lambda s, h, v: v["CPU Credits Remaining"].update(last=5), "warn", "5 burst"),
])
def test_each_trouble_is_named(change, level, says):
    site, host, vm = copy.deepcopy((SITE, HOST, VM))
    change(site, host, vm)
    troubles = [found for found in monitor.judge_health(site, host, vm) if found[0] != "ok"]
    assert len(troubles) == 1 and troubles[0][0] == level and says in troubles[0][1]


def test_the_minutes_while_the_machine_is_made_do_not_count_as_down():
    def point(at, value):
        return {"timeStamp": at, "average": value, "minimum": value, "maximum": value}
    answer = {"value": [{"name": {"value": "VmAvailabilityMetric"}, "timeseries": [{"data": [
        point("2026-12-25T22:14:00Z", 0), point("2026-12-25T23:00:00Z", 1)]}]}]}
    created = datetime(2026, 12, 25, 22, 15, tzinfo=UTC)
    assert monitor.summarize(answer, created)["VmAvailabilityMetric"]["min"] == 1


def costs(*rows, budget=50.0):
    return {"fetched": 0, "created": "2026-12-25T00:00:00+00:00", "budget": budget,
            "rows": [{"day": day, "service": service, "cost": cost, "currency": "USD"} for day, service, cost in rows]}


def test_costs_before_azure_bills_anything_are_an_estimate():
    got = monitor.judge_costs(costs(), datetime(2026, 12, 26, tzinfo=UTC))
    assert got["billed"] == 0 and got["unbilled_estimate"] == pytest.approx(24 * monitor.HOURLY, abs=0.01)
    assert got["month_estimate"] == pytest.approx(7 * 24 * monitor.HOURLY, abs=0.01)


def test_billed_days_are_not_estimated_again_and_last_month_is_apart():
    now = datetime(2027, 1, 3, 12, tzinfo=UTC)
    got = monitor.judge_costs(costs(("20261231", "VM", 1.0), ("20270101", "VM", 1.0), ("20270102", "VM", 1.0), ("20270102", "IP", 0.5)), now)
    assert (got["billed"], got["last_month"], got["services"]) == (2.5, 1.0, {"VM": 2.0, "IP": 0.5})
    assert got["unbilled_estimate"] == pytest.approx(12 * monitor.HOURLY, abs=0.01)
    assert got["days"] == {"20270101": 1.0, "20270102": 1.5}


@pytest.mark.parametrize(("spent", "budget", "level"), [(1.0, 50.0, "ok"), (60.0, 50.0, "FAIL"), (49.0, 50.0, "warn"), (1.0, None, "warn")])
def test_the_budget(spent, budget, level):
    assert monitor.judge_costs(costs(("20261226", "VM", spent), budget=budget), datetime(2026, 12, 27, 12, tzinfo=UTC))["finding"][0] == level


def test_the_request_log_counts_pages_not_their_pictures():
    def line(path, status=200, method="GET", at="2026-12-26T01:00:00Z"):
        return json.dumps({"ts": at, "logger": "bookstore.request", "path": path, "status": status, "method": method, "duration_ms": 10})
    got = probe.requests(["a line that is not JSON", '"nor an object"', line("/books/12"), line("/books/13"), line("/accounts/2fa/"), line("/covers/1.jpg"),
                          line("/api/v1/books", 401), line("/api/v1/ask", 503, "POST"), line("/old", at="2026-12-01T00:00:00Z")],
                         datetime(2026, 12, 20, tzinfo=UTC))
    assert got["days"] == {"2026-12-26": {"pages": 3, "api": 2, "errors": 1}}
    assert dict(got["pages"]) == {"/books/#": 2, "/accounts/2fa/": 1}
    assert got["errors"] == [("503 POST /api/v1/ask", 1)]
