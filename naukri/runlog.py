"""Run records: what each run did, in one place.

Every run (refresh, Naukri apply, LinkedIn apply) calls write_record(), which
writes run-record.json and a line in the GitHub run Summary. The workflow then
runs `python runlog.py --add run-record.json`, which appends the record to
run-logs/runs.csv and rebuilds run-logs/summary.md (one row per day: refreshes,
jobs found -> matched -> applied per platform, problems). The workflow commits
run-logs/, so the summary can be read on github.com from anywhere.

Records hold counts and short messages only: no passwords, cookies, answers
or profile details.
"""
import csv
import datetime as dt
import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

IST = dt.timezone(dt.timedelta(hours=5, minutes=30), "IST")
LOG_DIR = Path(os.environ.get("RUN_LOG_DIR", "run-logs"))
FIELDS = ["date", "time_ist", "workflow", "status", "duration_s", "session", "found", "matched",
          "applied", "skipped", "unknown_questions", "retries", "detail", "run_url"]
STARTED = time.time()
STARTED_AT = dt.datetime.now(IST)
LABELS = {"refresh": "Refresh", "naukri-apply": "Naukri apply", "linkedin-apply": "LinkedIn apply"}


def run_url():
    if not os.environ.get("GITHUB_RUN_ID"):
        return ""
    return (f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/"
            f"{os.environ.get('GITHUB_REPOSITORY')}/actions/runs/{os.environ['GITHUB_RUN_ID']}")


def write_record(workflow, status, path="run-record.json", **fields):
    """status: ok | failed | skipped | dry-run | diagnose."""
    rec = {"date": f"{STARTED_AT:%Y-%m-%d}", "time_ist": f"{STARTED_AT:%H:%M}", "workflow": workflow,
           "status": status, "duration_s": round(time.time() - STARTED), "run_url": run_url()}
    rec.update({k: v for k, v in fields.items() if v is not None})
    rec["detail"] = " ".join(str(rec.get("detail", "")).split())[:200]
    Path(path).write_text(json.dumps(rec), encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        counts = " · ".join(f"{k} {rec[k]}" for k in ("found", "matched", "applied", "skipped", "unknown_questions")
                            if k in rec)
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(f"**{LABELS.get(workflow, workflow)}: {status}** ({rec['duration_s']} s)"
                    + (f" · {counts}" if counts else "") + (f" · {rec['detail']}" if rec["detail"] else "") + "\n\n")
    return rec


def read_rows():
    p = LOG_DIR / "runs.csv"
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def add_record(path):
    p = Path(path)
    if not p.exists():
        print("No run record to add.")
        return
    rec = json.loads(p.read_text(encoding="utf-8"))
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = LOG_DIR / "runs.csv"
    new = not csv_path.exists()
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow({k: rec.get(k, "") for k in FIELDS})
    build_summary()
    print(f"Added {rec['workflow']} {rec['status']} to {csv_path}")


def _n(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def build_summary(days=14):
    rows = read_rows()
    by_day = defaultdict(list)
    for r in rows:
        by_day[r["date"]].append(r)
    lines = ["# Job bot: daily summary", "",
             "Newest day first. Written automatically after every run; details per run in `runs.csv`.", "",
             "| Day | Refresh | Naukri: found → matched → applied | LinkedIn: found → matched → applied | Problems |",
             "|---|---|---|---|---|"]
    for day in sorted(by_day, reverse=True)[:days]:
        rs = by_day[day]
        ref = [r for r in rs if r["workflow"] == "refresh" and r["status"] in ("ok", "failed", "skipped")]
        ref_txt = f"{sum(r['status'] == 'ok' for r in ref)}/{len(ref)} ok" if ref else "–"

        def apply_txt(wf):
            ap = [r for r in rs if r["workflow"] == wf and r["status"] in ("ok", "failed")]
            if not ap:
                return "–"
            s = lambda k: sum(_n(r[k]) for r in ap)
            return f"{s('found')} → {s('matched')} → **{s('applied')}**"

        problems = []
        for r in rs:
            if r["status"] in ("failed", "skipped"):
                problems.append(f"{LABELS.get(r['workflow'], r['workflow'])} {r['time_ist']} {r['status']}: {r['detail'][:80]}")
        uq = sum(_n(r["unknown_questions"]) for r in rs if r["status"] in ("ok", "failed"))
        if uq:
            problems.append(f"{uq} unanswered question(s) (see the apply run Summary)")
        lines.append(f"| {day} | {ref_txt} | {apply_txt('naukri-apply')} | {apply_txt('linkedin-apply')} | "
                     + ("<br>".join(p.replace("|", "/") for p in problems) or "none") + " |")
    if not by_day:
        lines.append("| – | – | – | – | no runs recorded yet |")
    (LOG_DIR / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--add":
        add_record(sys.argv[2])
    elif len(sys.argv) == 2 and sys.argv[1] == "--summary":
        build_summary()
    else:
        sys.exit("usage: python runlog.py --add run-record.json | --summary")
