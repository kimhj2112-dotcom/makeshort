"""작업 진행 상태 기록. 사용: python tools/job.py <job_id> --status scripting [--topic X] [--slug Y] [--note "..."]"""
import argparse
from datetime import datetime

from common import JOBS_FILE, read_json, write_json

STATUSES = ["queued", "planning", "awaiting_approval", "producing", "topic", "scripting", "visuals", "voice", "rendering", "reviewing",
            "uploading", "done", "failed"]

ap = argparse.ArgumentParser()
ap.add_argument("job_id")
ap.add_argument("--status", choices=STATUSES)
ap.add_argument("--topic")
ap.add_argument("--slug")
ap.add_argument("--note")
a = ap.parse_args()

jobs = read_json(JOBS_FILE, [])
job = next((j for j in jobs if j["id"] == a.job_id), None)
if job is None:
    job = {"id": a.job_id, "created": datetime.now().isoformat(timespec="seconds")}
    jobs.append(job)
for key in ("status", "topic", "slug"):
    val = getattr(a, key)
    if val:
        job[key] = val
if a.note:
    job.setdefault("log", []).append(a.note)
job["updated"] = datetime.now().isoformat(timespec="seconds")
write_json(JOBS_FILE, jobs)
print(f"{a.job_id}: {job.get('status')} {job.get('topic', '')} {job.get('slug', '')}")
