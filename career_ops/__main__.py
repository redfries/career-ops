"""Portable CLI. Every command emits one JSON result."""

import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
from uuid import uuid4

if __name__ == "__main__" and sys.version_info < (3, 11):
    sys.stdout.write(json.dumps({"error": "Use Python 3.11 or newer and reinstall requirements.txt."}) + "\n")
    sys.exit(1)

from . import apify, engine, job_queue, outreach, providers, readiness
from .inputs import InputError, decode_json, local_inputs, parse_job, parse_settings, read_bytes


def initialize(root):
    examples = readiness.EXAMPLES
    templates = {
        "resume/profile.json": b'{\n  "candidate": {"name": "", "email": ""},\n  "skills": [],\n'
                               b'  "experience": [],\n  "education": [],\n  "projects": [],\n'
                               b'  "memory": {"notes": [], "keep_skills": [], "omit_skills": [],\n'
                               b'             "keep_projects": [], "omit_projects": []}\n}\n',
        "settings.toml": (examples / "settings.toml").read_bytes(),
        "jobs/job.json": b'{\n  "title": "",\n  "company": "",\n  "url": "",\n'
                         b'  "description": "",\n  "keywords": [],\n  "questions": []\n}\n',
        ".env": (examples.parent / ".env.example").read_bytes(),
    }
    created, existing = [], []
    for name, data in templates.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("xb") as file:
                file.write(data)
            created.append(name)
        except FileExistsError:
            existing.append(name)
    return {"created": created, "existing": existing}


def new_preparation(root, db, job_file, url, queued=None):
    if job_file is not None:
        job_file = (root / job_file).resolve()
    job_data = None
    if queued is not None:
        job_data = queued["job_data"]
        if job_data is None:
            url = queued["url"]
    check, raw, key = readiness.inspect(root, job_file=job_file, url_intake=url is not None,
                                        posting_url=url, job_data=job_data)
    job_id = queued["id"] if queued is not None else None
    if queued is None and check["checks"]["job_input"]["state"] == "passed":
        with db:
            db.execute("BEGIN IMMEDIATE")
            job_id, _ = record_user_job(db, url, raw.get("job_input.json"))
    if not check["ready"]:
        result = {"prepared": False, "readiness": check}
        if job_id is not None:
            result["job_id"] = job_id
        return result, 1
    if url is not None:
        source = {"kind": "url", "url": url}
    elif queued is not None:
        source = {"kind": "queue"}
    else:
        source = {"kind": "file", "path": str(job_file)}
    source["job_id"] = job_id
    if queued is not None:
        source.update(origin=queued["origin"], origin_ref=queued["origin_ref"])
    run_id = uuid4().hex
    with db:
        db.execute("INSERT INTO job_runs VALUES (?, ?, 0)", (run_id, job_id))
    folder, meta = engine.start_run(root, raw, source, check, run_id=run_id)
    with db:
        db.execute("UPDATE job_runs SET published = 1 WHERE run_id = ?", (run_id,))
    with engine.locked(folder):
        result = engine.run_stages(folder, meta, raw, key)
    record_redirect(db, folder, meta, result)
    return result, 0 if result["prepared"] else 1


def record_user_job(db, url, data=None):
    if data is not None:
        url = parse_job(decode_json(data, "job JSON"))["url"]
    return job_queue.register(db, url, "user_supplied", job_data=data)


def record_redirect(db, folder, meta, result):
    if meta["source"]["kind"] == "url" and result["stages"]["ingest"]["state"] == "passed":
        job = engine.read_record(folder / "ingest/job.json")
        job_id = meta["source"]["job_id"]
        with db:
            job_queue.add_alias(db, job_id, job["url"])
            job_queue.fill_posting_labels(db, job_id, job["title"], job["company"])


def continue_preparation(root, run_id):
    folder = engine.run_folder(root, run_id)
    with engine.locked(folder):
        meta, raw = engine.load_run(folder)
        engine.ensure_dependencies()
        if meta["contract"] != engine.CONTRACT or meta.get("runtime") != engine.runtime_fingerprint():
            raise InputError("Engine code, Python version or PDF dependencies changed. Start a fresh run.")
        settings = parse_settings(raw["settings.toml"])
        accepted = engine.verify_receipts(folder, meta, settings)
        current = local_inputs(root)
        if meta["source"]["kind"] == "file":
            current["job_input.json"] = Path(meta["source"]["path"])
        for name, path in current.items():
            limit = 12_000_000 if name == "font.ttf" else 1_000_000
            data = read_bytes(path, limit) if path.exists() else None
            if data != raw.get(name):
                raise InputError(f"Input changed at {path.name}. Start a fresh run.")
        if meta["source"]["kind"] == "queue":
            with job_queue.database(root) as db:
                job = job_queue.select_job(db, meta["source"]["job_id"])
            if job["job_data"] != raw["job_input.json"]:
                raise InputError("The queued job changed. Start a fresh run.")
        needs_key = ("ingest" not in accepted and meta["source"]["kind"] == "url") or (
            "contacts" not in accepted and settings.contacts == "firecrawl")
        key = providers.credential(root) if needs_key else None
        result = engine.run_stages(folder, meta, raw, key=key)
        if meta["source"]["kind"] == "url" and "job_id" in meta["source"]:
            with job_queue.database(root) as db:
                record_redirect(db, folder, meta, result)
    return result, 0 if result["prepared"] else 1


def parser():
    cli = argparse.ArgumentParser(description="Prepare a verified, local job application bundle.")
    cli.add_argument("--workspace", type=Path, default=Path.cwd(), help="Directory for local inputs and runs.")
    commands = cli.add_subparsers(dest="command")
    commands.add_parser("init", help="Create missing local input templates.")
    commands.add_parser("demo", help="Exercise the engine on a synthetic application in a temporary directory.")
    doctor = commands.add_parser("doctor", help="Check setup, build example PDFs and probe enabled providers.")
    doctor_source = doctor.add_mutually_exclusive_group()
    doctor_source.add_argument("--url", action="store_true", help="Probe Firecrawl known-link intake.")
    doctor_source.add_argument("--job", type=Path, help="Also check a manually verified job file.")
    doctor_source.add_argument("--queued", type=int, metavar="JOB_ID", help="Check a posting in the queue.")
    doctor.add_argument("--apify", action="store_true", help="Check Apify account access without running an Actor.")
    doctor.add_argument("--resend", action="store_true", help="Check contact search and Resend setup without sending.")
    prepare = commands.add_parser("prepare", help="Check readiness and prepare or resume a real bundle.")
    posting = prepare.add_mutually_exclusive_group(required=True)
    posting.add_argument("--job", type=Path, help="Path to a manually verified job JSON.")
    posting.add_argument("--url", help="Public HTTPS posting with one JobPosting JSON-LD entry.")
    posting.add_argument("--next", action="store_true", help="Prepare the oldest job with no run.")
    posting.add_argument("--queued", type=int, metavar="JOB_ID", help="Prepare a specific job from the queue.")
    posting.add_argument("--resume", metavar="RUN_ID", help="Resume an unchanged, failed run.")
    discover = commands.add_parser("discover", help="Import jobs from Apify into the local queue.")
    discovery_source = discover.add_mutually_exclusive_group(required=True)
    discovery_source.add_argument("--actor", help="Apify Actor ID or owner/actor name. Starts a run.")
    discovery_source.add_argument("--dataset", help="Import an existing Apify dataset.")
    discover.add_argument("--input", type=Path, help="JSON input file for the Actor.")
    for name in apify.DEFAULT_FIELDS:
        discover.add_argument(f"--{name}-field", help=f"Dataset field path for {name}, such as job.{name}.")
    queue = commands.add_parser("queue", help="Record or review jobs in the SQLite queue.")
    queue_commands = queue.add_subparsers(dest="queue_command", required=True)
    queue_add = queue_commands.add_parser("add", help="Record a job without preparing it.")
    queue_source = queue_add.add_mutually_exclusive_group(required=True)
    queue_source.add_argument("--job", type=Path, help="Path to a manually verified job JSON.")
    queue_source.add_argument("--url", help="Public HTTPS posting link.")
    queue_list = queue_commands.add_parser("list", help="List recorded jobs and their preparation state.")
    queue_list.add_argument("--state", choices=job_queue.STATES)
    preview = commands.add_parser("preview-outreach", help="Check a public work contact and preview the exact email.")
    preview.add_argument("run_id")
    preview.add_argument("--contact", type=Path, required=True, help="JSON file with name, email, and source_url.")
    send = commands.add_parser("send-outreach", help="Send the approved preview once through Resend.")
    send.add_argument("run_id")
    send.add_argument("--approve", required=True, metavar="APPROVAL_SHA256", help="SHA from the reviewed preview.")
    commands.add_parser("status", help="Read and verify run receipts.").add_argument("run_id")
    commands.add_parser("confirm-applied", help="Record an already-submitted application.").add_argument("run_id")
    return cli


def dispatch(args):
    root = args.workspace.resolve()
    if not root.is_dir():
        raise InputError("Workspace directory is missing. Open the repository or give an existing --workspace.")
    if args.command is None:
        initialize(root)
        result, _, _ = readiness.inspect(root)
        return result, 0 if result["ready"] else 1
    if args.command == "init":
        return initialize(root), 0
    if args.command == "demo":
        engine.ensure_dependencies()
        return {"demo": "passed", **readiness.smoke()}, 0
    if args.command == "doctor":
        job = (root / args.job).resolve() if args.job is not None else None
        data = None
        posting_url = None
        if args.queued is not None:
            with job_queue.database(root) as db:
                queued = job_queue.select_job(db, args.queued)
            data = queued["job_data"]
            posting_url = queued["url"] if data is None else None
        result, _, _ = readiness.inspect(root, job_file=job, url_intake=args.url or posting_url is not None,
                                         job_data=data, posting_url=posting_url,
                                         check_apify=args.apify, check_resend=args.resend)
        return result, 0 if result["ready"] else 1
    if args.command == "discover":
        return apify.discover(root, args)
    if args.command == "queue":
        with job_queue.database(root) as db:
            if args.queue_command == "list":
                return {"jobs": job_queue.list_jobs(db, root, args.state)}, 0
            data = read_bytes(root / args.job) if args.job is not None else None
            with db:
                db.execute("BEGIN IMMEDIATE")
                job_id, added = record_user_job(db, args.url, data)
            return {"job_id": job_id, "added": added}, 0
    if args.command == "prepare":
        if args.resume:
            return continue_preparation(root, args.resume)
        with job_queue.database(root) as db, engine.locked(root / "jobs", "Another job preparation is active."):
            with db:
                job_queue.reconcile_reservations(db, root)
            queued = job_queue.select_job(db, args.queued) if args.next or args.queued is not None else None
            if args.next and queued is None:
                return {"prepared": False, "queue_empty": True}, 0
            return new_preparation(root, db, args.job, args.url, queued)
    folder = engine.run_folder(root, args.run_id)
    if args.command == "preview-outreach":
        return outreach.preview(root, folder, root / args.contact), 0
    if args.command == "send-outreach":
        return outreach.send(root, folder, args.approve), 0
    result = engine.confirm_submission(folder) if args.command == "confirm-applied" else engine.report(folder)
    if args.command == "status" and (folder / outreach.RECEIPT).is_file():
        meta, _ = engine.load_run(folder)
        result["outreach_send"] = outreach.recorded_state(folder, meta)
    return result, 0 if result["prepared"] else 1


def main():
    args = parser().parse_args()
    try:
        result, status = dispatch(args)
    except InputError as exc:
        result, status = {"error": str(exc)}, 1
    except OSError as exc:
        result, status = {"error": f"Local filesystem operation failed ({type(exc).__name__}). "
                                 "Check workspace permissions and disk space."}, 1
    except sqlite3.Error as exc:
        result, status = {"error": f"Could not access jobs/queue.sqlite3 ({type(exc).__name__}). "
                                 "Check workspace access and retry."}, 1
    sys.stdout.write(json.dumps(result, ensure_ascii=True, indent=2, allow_nan=False) + "\n")
    return status


if __name__ == "__main__":
    # ReportLab reads these process-wide variables even with invariant=True.
    # Set the rendering environment once, in the dedicated CLI process.
    os.environ["SOURCE_DATE_EPOCH"] = "946684800"
    for name in tuple(os.environ):
        if name.startswith("RL_"):
            del os.environ[name]
    sys.exit(main())
