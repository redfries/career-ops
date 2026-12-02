"""Portable CLI. Every command emits one JSON result."""

import argparse
import json
import os
from pathlib import Path
import sys

if __name__ == "__main__" and sys.version_info < (3, 11):
    sys.stdout.write(json.dumps({"error": "Use Python 3.11 or newer and reinstall requirements.txt."}) + "\n")
    sys.exit(1)

from . import engine, providers, readiness
from .inputs import InputError, local_inputs, parse_settings, read_bytes


def initialize(root):
    examples = readiness.EXAMPLES
    templates = {
        "resume/profile.json": b'{\n  "candidate": {"name": "", "email": ""},\n  "skills": [],\n'
                               b'  "experience": [],\n  "education": [],\n  "projects": []\n}\n',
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


def new_preparation(root, job_file, url):
    if job_file is not None:
        job_file = (root / job_file).resolve()
    check, raw, key = readiness.inspect(root, job_file=job_file, url_intake=url is not None, posting_url=url)
    if not check["ready"]:
        return {"prepared": False, "readiness": check}, 1
    source = {"kind": "url", "url": url} if url is not None else {"kind": "file", "path": str(job_file)}
    folder, meta = engine.start_run(root, raw, source, check)
    with engine.locked(folder):
        result = engine.run_stages(folder, meta, raw, key)
    return result, 0 if result["prepared"] else 1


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
        needs_key = ("ingest" not in accepted and meta["source"]["kind"] == "url") or (
            "contacts" not in accepted and settings.contacts == "firecrawl")
        key = providers.credential(root) if needs_key else None
        result = engine.run_stages(folder, meta, raw, key=key)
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
    prepare = commands.add_parser("prepare", help="Check readiness and prepare or resume a real bundle.")
    posting = prepare.add_mutually_exclusive_group(required=True)
    posting.add_argument("--job", type=Path, help="Path to a manually verified job JSON.")
    posting.add_argument("--url", help="Public HTTPS posting with one JobPosting JSON-LD entry.")
    posting.add_argument("--resume", metavar="RUN_ID", help="Resume an unchanged, failed run.")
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
        result, _, _ = readiness.inspect(root, job_file=job, url_intake=args.url)
        return result, 0 if result["ready"] else 1
    if args.command == "prepare":
        if args.resume:
            return continue_preparation(root, args.resume)
        return new_preparation(root, args.job, args.url)
    folder = engine.run_folder(root, args.run_id)
    result = engine.confirm_submission(folder) if args.command == "confirm-applied" else engine.report(folder)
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
