"""Demonstration client for a running Orbita Trends API.

Starts from the seeded demo database, exercises the required REST endpoints,
polls background jobs and saves the profile, topics and PDF/HTML report into
docs/.

Run:
    .venv/Scripts/python scripts/seed_demo.py --reset
    .venv/Scripts/uvicorn app.main:app --port 8000
    .venv/Scripts/python scripts/demo_scenario.py
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def request(method: str, url: str, headers: dict[str, str], payload: dict | None = None, raw: bool = False):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    for key, value in headers.items():
        req.add_header(key, value)
    if payload is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=120) as response:
            body = response.read()
            if raw:
                return response.status, body, dict(response.headers)
            return response.status, json.loads(body.decode("utf-8")), dict(response.headers)
    except urllib.error.HTTPError as exc:
        body = exc.read()
        try:
            parsed = json.loads(body.decode("utf-8"))
        except Exception:  # noqa: BLE001
            parsed = body.decode("utf-8", errors="replace")
        return exc.code, parsed, dict(exc.headers)


def poll_job(base_url: str, headers: dict[str, str], job_id: int, timeout: float = 90.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        code, body, _ = request("GET", f"{base_url}/api/v1/jobs/{job_id}", headers)
        if code == 200 and body.get("status") in ("done", "failed"):
            return body
        time.sleep(0.4)
    raise TimeoutError(f"job {job_id} not finished in {timeout}s")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--user-id", type=int, default=2)
    parser.add_argument("--api-key", default="orbita-trends-dev-key")
    parser.add_argument("--admin-key", default="orbita-trends-admin-dev-key")
    parser.add_argument("--horizon", type=int, default=4)
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    headers = {"X-API-Key": args.api_key, "X-User-Id": str(args.user_id)}
    admin_headers = {"X-API-Key": args.admin_key}
    DOCS.mkdir(exist_ok=True)

    code, health, _ = request("GET", f"{base}/api/v1/health", headers)
    print("health:", code, health.get("status"), "orbita:", health.get("orbita_source", {}).get("available"))

    # 1. Activity intake + idempotency demonstration.
    event_payload = {
        "user_id": args.user_id,
        "post_id": 112,
        "type": "like",
        "occurred_at": datetime(2026, 12, 12, 19, 30, 0).isoformat(),
    }
    code, accepted, _ = request("POST", f"{base}/api/v1/activity", headers, event_payload)
    print("activity:", code, accepted)
    code, duplicate, _ = request("POST", f"{base}/api/v1/activity", headers, event_payload)
    print("activity duplicate:", code, duplicate)
    if accepted.get("job_id"):
        job = poll_job(base, headers, accepted["job_id"])
        print("corpus job:", job["status"], job.get("result"))

    # 2. Forecast request -> background job.
    code, queued, _ = request(
        "POST", f"{base}/api/v1/forecast", headers, {"user_id": args.user_id, "horizon": args.horizon}
    )
    print("forecast request:", code, queued)
    if code not in (200, 202):
        raise SystemExit(1)
    job = poll_job(base, headers, queued["job_id"])
    print("forecast job:", job["status"], job.get("result"))
    if job["status"] != "done":
        raise SystemExit(job.get("error") or "forecast job failed")

    # 3. Profile and topics.
    code, profile, _ = request("GET", f"{base}/api/v1/profile/{args.user_id}", headers)
    print("profile:", code, profile.get("status"), "sufficient:", profile.get("sufficient"))
    (DOCS / "demo-output.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    if code == 200 and profile.get("status") == "ready":
        print("topics:")
        for item in profile["topics"]:
            print(
                f"  - {item['name']}: weight={item['weight']:.3f}, trend={item['trend_score']:.1f}, "
                f"stability={item['stability']:.2f}, direction={item['direction']}, "
                f"change={item['projected_change_pct']:+.1f}%"
            )
        print("factors:")
        for item in profile["factors"]:
            print(
                f"  - {item['code']}: share={item['variance_share']:.3f}, trend={item['trend_score']:.1f}, "
                f"confidence={item['confidence']:.2f}, {item['interpretation']}"
            )
        print("metrics:", profile.get("metrics"))
    code, topics, _ = request("GET", f"{base}/api/v1/topics/{args.user_id}", headers)
    print("topics endpoint:", code, topics.get("status"), "count:", len(topics.get("topics", [])))
    (DOCS / "demo-topics.json").write_text(json.dumps(topics, ensure_ascii=False, indent=2), encoding="utf-8")

    # 4. PDF and HTML reports.
    code, pdf, response_headers = request("GET", f"{base}/api/v1/profile/{args.user_id}/report?format=pdf", headers, raw=True)
    if code == 200:
        (DOCS / "demo-profile.pdf").write_bytes(pdf)
        print("pdf report:", len(pdf), "bytes", response_headers.get("Content-Disposition"))
    else:
        print("pdf report failed:", code, pdf)
    code, html, _ = request("GET", f"{base}/api/v1/profile/{args.user_id}/report?format=html", headers, raw=True)
    if code == 200:
        (DOCS / "demo-profile.html").write_bytes(html)
        print("html report:", len(html), "bytes")

    # 5. Admin journal/metrics and CSV.
    code, metrics, _ = request("GET", f"{base}/api/v1/admin/metrics", admin_headers)
    print("admin metrics:", code, metrics)
    (DOCS / "demo-admin-metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    code, logs, _ = request("GET", f"{base}/api/v1/admin/logs?limit=30", admin_headers)
    print("journal entries:", code, len(logs) if isinstance(logs, list) else logs)
    code, csv_data, _ = request("GET", f"{base}/api/v1/admin/export/logs.csv?limit=100", admin_headers, raw=True)
    if code == 200:
        (DOCS / "demo-logs.csv").write_bytes(csv_data)
        print("csv logs:", len(csv_data), "bytes")
    print("done")


if __name__ == "__main__":
    main()
