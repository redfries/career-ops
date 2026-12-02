"""Run the stage contract with atomic, hash-checked receipts."""

from contextlib import contextmanager
import datetime as dt
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from uuid import uuid4

from . import providers, resume
from .inputs import InputError, decode_json, parse_job, parse_profile, parse_settings, read_bytes

CONTRACT = 2
STAGES = {
    "preflight": ("readiness.json",),
    "ingest": ("job.json", "source.json"),
    "taxonomy": ("keywords.json",),
    "resume": ("resume_content.json", "resume.pdf"),
    "review": ("canonical_review.json",),
    "ats": ("pdf_verification.json",),
    "contacts": ("contact_leads.json",),
    "package": ("form_answers.json",),
    "outreach": ("outreach_draft.txt",),
    "cockpit": ("handoff.json",),
}
OPTIONAL = {"contacts", "outreach"}
ATTEMPTS = 3
DEPENDENCIES = ("pypdf", "reportlab")

# Each worker receives one bundle containing only these named inputs.
PROFILE = "inputs/profile.json"
SETTINGS = "inputs/settings.toml"
FONT = "inputs/font.ttf"
JOB = "ingest/job.json"
TERMS = "taxonomy/keywords.json"
DRAFT = "resume/resume_content.json"
PDF = "resume/resume.pdf"
FORM = "package/form_answers.json"
STAGE_INPUTS = {
    "preflight": ("run.json#readiness",),
    "ingest": ("run.json#source", "inputs/job_input.json"),
    "taxonomy": (JOB, PROFILE),
    "resume": (PROFILE, SETTINGS, TERMS, FONT),
    "review": (PROFILE, SETTINGS, TERMS, DRAFT),
    "ats": (SETTINGS, TERMS, DRAFT, PDF),
    "contacts": (SETTINGS, JOB),
    "package": (PROFILE, JOB),
    "outreach": (SETTINGS, JOB, PROFILE),
    "cockpit": (SETTINGS, JOB, DRAFT, FORM),
}


def now():
    return dt.datetime.now(dt.timezone.utc)


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def digest(data):
    return sha256(data).hexdigest()


def write_atomic(path, data):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".tmp-", delete=False) as target:
            tmp = Path(target.name)
            target.write(data)
            target.flush()
            os.fsync(target.fileno())
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


@contextmanager
def locked(folder, busy_message="This application run is already active."):
    with (folder / ".lock").open("a+b") as file:
        file.seek(0, 2)
        if file.tell() == 0:
            file.write(b"\x00")
            file.flush()
        file.seek(0)
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise InputError(busy_message) from exc
        else:
            import fcntl
            try:
                fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise InputError(busy_message) from exc
        yield  # Closing the descriptor releases the OS lock, including after a crash.


def runtime_fingerprint():
    module = Path(__file__).resolve().parent
    return {
        "code": {path.name: digest(path.read_bytes()) for path in sorted(module.glob("*.py"))},
        "python": sys.version.split()[0],
        "packages": {name: version(name) for name in DEPENDENCIES},
    }


def run_folder(root, run_id):
    if not re.fullmatch(r"[a-f0-9]{32}", run_id):
        raise InputError("Use the 32-character run ID from the preparation result.")
    folder = root / "runs" / run_id
    if not folder.is_dir() or folder.is_symlink():
        raise InputError("That run is unavailable in this workspace.")
    return folder


def start_run(root, raw, source, readiness, *, run_id=None):
    if readiness.get("ready") is not True:
        raise InputError("Readiness must pass before creating a run.")
    run_id = run_id or uuid4().hex
    runs = root / "runs"
    runs.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=runs, prefix=".new-") as directory:
        staging = Path(directory) / "run"
        staging.mkdir()
        (staging / "inputs").mkdir()
        (staging / "attempts").mkdir()
        for name, data in raw.items():
            (staging / "inputs" / name).write_bytes(data)
        meta = {
            "contract": CONTRACT, "run_id": run_id, "created_at": now().isoformat(),
            "source": source, "inputs": {name: digest(data) for name, data in raw.items()},
            "runtime": runtime_fingerprint(), "readiness": readiness,
        }
        (staging / "run.json").write_bytes(encoded(meta))
        folder = runs / run_id
        staging.rename(folder)
    return folder, meta


def read_record(path):
    return decode_json(read_bytes(path, 16_000_000), path.name)


def load_run(folder):
    meta = read_record(folder / "run.json")
    if (not isinstance(meta, dict) or meta.get("contract") not in (1, CONTRACT)
            or meta.get("run_id") != folder.name):
        raise InputError("This run has an invalid or unsupported manifest.")
    if meta["contract"] == CONTRACT and (
        not isinstance(meta.get("readiness"), dict) or meta["readiness"].get("ready") is not True
    ):
        raise InputError("Missing accepted readiness evidence in the run manifest.")
    source = meta.get("source")
    if not isinstance(source, dict) or source.get("kind") not in ("file", "url", "demo", "queue"):
        raise InputError("This run has invalid source information.")
    inputs = meta.get("inputs")
    allowed = {"profile.json", "settings.toml", "font.ttf", "job_input.json"}
    required = {"profile.json", "settings.toml"}
    if source["kind"] in ("file", "demo", "queue"):
        required.add("job_input.json")
    if (not isinstance(inputs, dict) or not required <= inputs.keys() <= allowed
            or (source["kind"] == "url" and "job_input.json" in inputs)):
        raise InputError("This run has invalid input names.")
    raw = {}
    for name, expected in inputs.items():
        path = folder / "inputs" / name
        raw[name] = read_bytes(path, 16_000_000)
        if path.is_symlink() or digest(raw[name]) != expected:
            raise InputError(f"Run snapshot changed at inputs/{name}. Start a fresh run.")
    return meta, raw


def skip_reason(stage, settings):
    if stage == "contacts" and settings.contacts == "off":
        return "Contact research is disabled in settings.toml."
    if stage == "outreach" and not settings.outreach_draft:
        return "Outreach drafting is disabled in settings.toml."
    return None


def input_hashes(stage, meta, accepted, settings):
    paths = (SETTINGS,) if skip_reason(stage, settings) else STAGE_INPUTS[stage]
    result = {}
    for path in paths:
        if path.startswith("run.json#"):
            result[path] = digest(encoded(meta[path.split("#")[1]]))
        else:
            parent, name = path.split("/")
            if parent == "inputs":
                if name in meta["inputs"]:
                    result[path] = meta["inputs"][name]
            else:
                result[path] = accepted[parent]["artifacts"][name]
    return result


def previous_hash(accepted):
    if accepted:
        return digest(encoded(next(reversed(accepted.values()))))
    return None


def needs_observation(stage, meta, settings):
    return ((stage == "ingest" and meta["source"]["kind"] == "url")
            or (stage == "contacts" and settings.contacts == "firecrawl"))


def verify_receipts(folder, meta, settings):
    accepted = {}
    gap = False
    run_hash = digest(encoded(meta))
    for stage, files in STAGES.items():
        path = folder / stage
        if not path.exists():
            gap = True
            continue
        if gap or path.is_symlink():
            raise InputError(f"Invalid stage order or location at {stage}. Start a fresh run.")
        receipt = read_record(path / "receipt.json")
        if (not isinstance(receipt, dict) or receipt.get("stage") != stage
                or receipt.get("run_sha256") != run_hash or type(receipt.get("attempt")) is not int
                or not 1 <= receipt["attempt"] <= ATTEMPTS):
            raise InputError(f"Invalid {stage} receipt. Start a fresh run.")
        state = receipt.get("state")
        record_files = {"receipt.json"}
        if meta["contract"] == CONTRACT:
            reason = skip_reason(stage, settings)
            sources = input_hashes(stage, meta, accepted, settings)
            if needs_observation(stage, meta, settings):
                snapshot = path / "observation.json"
                if snapshot.is_symlink():
                    raise InputError(f"Invalid observation location at {stage}.")
                sources[f"{stage}/observation.json"] = digest(read_bytes(snapshot, 16_000_000))
                record_files.add("observation.json")
            if (receipt.get("inputs") != sources
                    or "previous_receipt_sha256" not in receipt
                    or receipt["previous_receipt_sha256"] != previous_hash(accepted)
                    or state != ("skipped" if reason else "passed") or receipt.get("reason") != reason):
                raise InputError(f"Invalid {stage} handoff. Start a fresh run.")
        if state == "passed":
            expected = set(files)
        elif state == "skipped" and stage in OPTIONAL and isinstance(receipt.get("reason"), str):
            expected = set()
        else:
            raise InputError(f"Invalid {stage} outcome. Start a fresh run.")
        hashes = receipt.get("artifacts")
        if (not isinstance(hashes, dict) or set(hashes) != expected
                or {file.name for file in path.iterdir()} != expected | record_files):
            raise InputError(f"Unexpected files in {stage}. Start a fresh run.")
        for filename in expected:
            artifact = path / filename
            if artifact.is_symlink() or digest(read_bytes(artifact, 16_000_000)) != hashes[filename]:
                raise InputError(f"Accepted artifact changed at {stage}/{filename}. Start a fresh run.")
        accepted[stage] = receipt
    return accepted


def stage_action(stage, inputs):
    def load(path):
        return decode_json(inputs[path], path)

    if stage == "preflight":
        return {"readiness.json": inputs["run.json#readiness"]}, None

    settings = parse_settings(inputs[SETTINGS]) if SETTINGS in inputs else None
    reason = skip_reason(stage, settings)
    if reason:
        return {}, reason
    profile = parse_profile(load(PROFILE)) if PROFILE in inputs else None

    if stage == "ingest":
        if "ingest/observation.json" in inputs:
            evidence = load("ingest/observation.json")
            observed_at = dt.datetime.fromisoformat(evidence["observed_at"])
            job = providers.job_from_posting(evidence["jobposting"], evidence["source_url"], observed_at)
        else:
            job = parse_job(load("inputs/job_input.json"))
            intake = load("run.json#source")
            evidence = {"method": intake.get("origin", "user_supplied"), "source_url": job["url"],
                        "job_input_sha256": digest(inputs["inputs/job_input.json"])}
            if intake.get("origin_ref"):
                evidence["origin_ref"] = intake["origin_ref"]
        return {"job.json": job, "source.json": evidence}, None

    if stage == "taxonomy":
        return {"keywords.json": resume.taxonomy(load(JOB), profile)}, None

    if stage == "resume":
        terms = load(TERMS)["terms"]
        draft = resume.compose(profile, terms, settings)
        return {"resume_content.json": draft,
                "resume.pdf": resume.render_pdf(draft, settings, inputs.get(FONT))}, None

    if stage == "review":
        draft = load(DRAFT)
        terms = load(TERMS)["terms"]
        return {"canonical_review.json": resume.review(draft, profile, terms, settings)}, None

    if stage == "ats":
        draft = load(DRAFT)
        terms = load(TERMS)["terms"]
        pdf = inputs[PDF]
        return {"pdf_verification.json": resume.verify_pdf(pdf, draft, settings, terms)}, None

    if stage == "contacts":
        return {"contact_leads.json": providers.contact_leads(load("contacts/observation.json")["rows"])}, None

    if stage == "package":
        job = load(JOB)
        stored = {item["question"]: (i, item["answer"]) for i, item in enumerate(profile["answers"])}
        answers = []
        for question in job["questions"]:
            match = stored.get(question["question"])
            answer = None if match is None else match[1]
            source = None if match is None else f"/answers/{match[0]}/answer"
            answers.append({**question, "answer": answer, "source": source})
        return {"form_answers.json": {
            "questions_supplied": bool(job["questions"]),
            "answers": answers,
            "unresolved_ids": [entry["id"] for entry in answers if entry["answer"] is None],
        }}, None

    if stage == "outreach":
        job = load(JOB)
        name = profile["candidate"]["name"]
        message = f"Hello,\n\nI am interested in the {job['title']} role at {job['company']}.\n\nRegards,\n{name}\n"
        return {"outreach_draft.txt": message.encode("utf-8")}, None

    if stage == "cockpit":
        draft = load(DRAFT)
        form = load(FORM)
        handoff = {
            "portal_url": load(JOB)["url"],
            "resume_pdf": "resume/resume.pdf",
            "form_answers": "package/form_answers.json",
            "pdf_verification": "ats/pdf_verification.json",
            "resume_content": "resume/resume_content.json",
            "contact_leads": "contacts/contact_leads.json" if settings.contacts != "off" else None,
            "outreach_draft": "outreach/outreach_draft.txt" if settings.outreach_draft else None,
            "questions_supplied": form["questions_supplied"],
            "unresolved_ids": form["unresolved_ids"],
            "omitted_source_paths": draft["omitted_source_paths"],
        }
        if settings.outreach_send:
            handoff["outreach_state"] = "pending_contact_review"
        return {"handoff.json": handoff}, None

    raise ValueError(f"Unknown stage {stage}")


def last_attempt(folder, stage):
    path = folder / "attempts" / (stage + ".json")
    if not path.exists():
        return {}
    record = read_record(path)
    if (not isinstance(record, dict) or type(record.get("attempt")) is not int
            or not 1 <= record["attempt"] <= ATTEMPTS
            or record.get("state") not in ("attempting", "failed")):
        raise InputError(f"Invalid attempt record for {stage}. Start a fresh run.")
    return record


def collect_inputs(folder, stage, meta, accepted, settings, key):
    hashes = input_hashes(stage, meta, accepted, settings)
    inputs = {}
    for path, expected in hashes.items():
        if path.startswith("run.json#"):
            data = encoded(meta[path.split("#")[1]])
        else:
            data = read_bytes(folder / path, 16_000_000)
        if digest(data) != expected:
            raise InputError(f"Input changed at {path}. Start a fresh run.")
        inputs[path] = data
    if needs_observation(stage, meta, settings):
        if stage == "ingest":
            observation = providers.observe_posting(meta["source"]["url"], key, now())
        else:
            observation = providers.observe_contacts(decode_json(inputs[JOB], JOB), key)
        path = f"{stage}/observation.json"
        data = encoded(observation)
        if len(data) > 16_000_000:
            raise InputError(f"{stage} provider observation exceeds the run file size limit.")
        inputs[path] = data
        hashes[path] = digest(data)
    return inputs, hashes


def run_stages(folder, meta, raw, key=None):
    settings = parse_settings(raw["settings.toml"])
    accepted = verify_receipts(folder, meta, settings)
    run_hash = digest(encoded(meta))
    for stage, outputs in STAGES.items():
        if stage in accepted:
            continue
        status_file = folder / "attempts" / (stage + ".json")
        previous = last_attempt(folder, stage)
        number = previous.get("attempt", 0) + 1
        if number > ATTEMPTS:
            raise InputError(f"{stage} reached its {ATTEMPTS}-attempt limit. Correct the issue and start a fresh run.")
        record = {"attempt": number, "state": "attempting"}
        write_atomic(status_file, encoded(record))
        try:
            inputs, hashes_in = collect_inputs(folder, stage, meta, accepted, settings, key)
            artifacts, reason = stage_action(stage, inputs)
            expected_reason = skip_reason(stage, settings)
            expected = set() if expected_reason else set(outputs)
            if reason != expected_reason or set(artifacts) != expected:
                raise InputError(f"{stage} did not produce the expected files.")
            with tempfile.TemporaryDirectory(dir=folder, prefix=".work-") as work:
                publication = Path(work) / "commit"
                publication.mkdir()
                if f"{stage}/observation.json" in inputs:
                    (publication / "observation.json").write_bytes(inputs[f"{stage}/observation.json"])
                hashes = {}
                for name, artifact in artifacts.items():
                    content = artifact if isinstance(artifact, bytes) else encoded(artifact)
                    if len(content) > 16_000_000:
                        raise InputError(f"{stage}/{name} exceeds the run file size limit.")
                    (publication / name).write_bytes(content)
                    hashes[name] = digest(content)
                receipt = {
                    "run_sha256": run_hash, "stage": stage, "attempt": number,
                    "state": "skipped" if reason else "passed", "artifacts": hashes,
                    "inputs": hashes_in, "previous_receipt_sha256": previous_hash(accepted),
                }
                if reason:
                    receipt["reason"] = reason
                (publication / "receipt.json").write_bytes(encoded(receipt))
                publication.rename(folder / stage)
                accepted[stage] = receipt
        except (InputError, OSError, ValueError) as exc:
            message = str(exc) if isinstance(exc, InputError) else f"{stage}: local processing failed ({type(exc).__name__})."
            write_atomic(status_file, encoded({**record, "state": "failed", "error": message}))
            return report(folder)
    return report(folder)


def report(folder):
    meta, raw = load_run(folder)
    accepted = verify_receipts(folder, meta, parse_settings(raw["settings.toml"]))
    outcomes = {}
    for stage in STAGES:
        if stage in accepted:
            receipt = accepted[stage]
            outcomes[stage] = {key: receipt[key] for key in ("state", "attempt", "reason") if key in receipt}
        else:
            outcomes[stage] = last_attempt(folder, stage) or {"state": "blocked"}
    prepared = len(accepted) == len(STAGES)
    result = {"run_id": meta["run_id"], "folder": str(folder), "prepared": prepared,
              "stages": outcomes, "portal_state": "candidate_submission_pending"}
    if "job_id" in meta["source"]:
        result["job_id"] = meta["source"]["job_id"]
    if prepared:
        handoff = read_record(folder / "cockpit" / "handoff.json")
        result["handoff"] = handoff
        if (folder / "submitted.json").exists():
            confirmation = read_record(folder / "submitted.json")
            if not isinstance(confirmation, dict) or confirmation.get("run_sha256") != digest(encoded(meta)):
                raise InputError("Submission confirmation does not match this run.")
            result["portal_state"] = "candidate_confirmed_submission"
    return result


def confirm_submission(folder):
    with locked(folder):
        status = report(folder)
        if not status["prepared"]:
            raise InputError("Complete and verify preparation before recording candidate submission.")
        if status["portal_state"] != "candidate_confirmed_submission":
            meta, _ = load_run(folder)
            write_atomic(folder / "submitted.json", encoded({
                "run_sha256": digest(encoded(meta)), "confirmed_at": now().isoformat(),
            }))
        return report(folder)


def ensure_dependencies():
    requirements = Path(__file__).resolve().parents[1] / "requirements.txt"
    try:
        lines = read_bytes(requirements, 32_768).decode("utf-8-sig").splitlines()
        pins = dict(line.strip().split("==", 1) for line in lines
                    if line.strip() and not line.lstrip().startswith("#"))
        expected = {name: pins[name] for name in DEPENDENCIES}
    except (KeyError, ValueError) as exc:
        raise InputError("requirements.txt: restore the version pins from the repository.") from exc

    installed = {}
    problems = []
    for name, required in expected.items():
        try:
            actual = version(name)
        except PackageNotFoundError:
            problems.append(f"{name} is missing (requires {required}).")
            continue
        installed[name] = actual
        if actual != required:
            problems.append(f"{name} is {actual} (requires {required}).")
    if problems:
        raise InputError(" ".join(problems))
    try:
        import pypdf
        import reportlab
    except ImportError as exc:
        raise InputError("The PDF libraries are installed but Python cannot import them.") from exc
    return installed
