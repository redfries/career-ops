"""Local job identities, discovery records, and links to preparation runs."""

from contextlib import contextmanager
import re
import sqlite3
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from . import engine
from .inputs import InputError, decode_json, is_public_url, parse_job

STATES = ("queued", "incomplete", "failed", "prepared", "applied")
TRACKING = {"fbclid", "gclid", "msclkid", "trk", "trackingid"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    url TEXT NOT NULL,
    title TEXT,
    company TEXT,
    job_data BLOB,
    origin TEXT NOT NULL,
    origin_ref TEXT,
    added_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS job_keys (
    identity TEXT PRIMARY KEY,
    job_id INTEGER NOT NULL REFERENCES jobs(id)
);
CREATE TABLE IF NOT EXISTS job_runs (
    run_id TEXT PRIMARY KEY,
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    published INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS job_runs_job_id ON job_runs(job_id);
CREATE TABLE IF NOT EXISTS queue_metadata (name TEXT PRIMARY KEY);
"""


def identity(url):
    if not is_public_url(url):
        raise InputError("Use a public HTTPS job posting URL.")
    parsed = urlsplit(url)
    host = parsed.hostname.encode("idna").decode("ascii")
    query = parse_qsl(parsed.query, keep_blank_values=True)
    values = dict(query)
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        match = re.fullmatch(r"/(?:jobs/view|jobs-guest/jobs/api/jobPosting)/(?:[^/]+-)?([0-9]+)/?", parsed.path)
        posting_id = match[1] if match else values.get("currentJobId", "")
        if re.fullmatch(r"[0-9]+", posting_id):
            return f"linkedin:{posting_id}"
    if host == "indeed.com" or host.endswith(".indeed.com"):
        posting_id = values.get("jk") or values.get("vjk", "")
        if re.fullmatch(r"[0-9a-fA-F]{16}", posting_id):
            return f"indeed:{posting_id.lower()}"
    parameters = [(name, value) for name, value in query
                  if not name.lower().startswith("utm_") and name.lower() not in TRACKING]
    query = urlencode(sorted(parameters, key=lambda pair: pair[0]))
    return urlunsplit(("https", host, parsed.path or "/", query, parsed.fragment))


@contextmanager
def database(root):
    directory = root / "jobs"
    directory.mkdir(exist_ok=True)
    db = sqlite3.connect(directory / "queue.sqlite3")
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA)
        if db.execute("SELECT 1 FROM queue_metadata WHERE name = 'legacy_runs'").fetchone() is None:
            with db:
                db.execute("BEGIN IMMEDIATE")
                if db.execute("SELECT 1 FROM queue_metadata WHERE name = 'legacy_runs'").fetchone() is None:
                    import_existing_runs(db, root)
                    db.execute("INSERT INTO queue_metadata VALUES ('legacy_runs')")
        yield db
    finally:
        db.close()


def register(db, url, origin, *, job_data=None, title=None, company=None, origin_ref=None):
    key = identity(url)
    if job_data is not None:
        job = parse_job(decode_json(job_data, "job JSON"))
        if job["url"] != url:
            raise InputError("The queued job URL differs from the job JSON URL.")
        title, company = job["title"], job["company"]
    existing = db.execute(
        "SELECT jobs.* FROM jobs JOIN job_keys ON jobs.id = job_keys.job_id WHERE identity = ?", (key,)
    ).fetchone()
    record = (url, title, company, job_data, origin, origin_ref)
    if existing is None:
        job_id = db.execute(
            """INSERT INTO jobs (url, title, company, job_data, origin, origin_ref, added_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""", (*record, engine.now().isoformat())
        ).lastrowid
        db.execute("INSERT INTO job_keys VALUES (?, ?)", (key, job_id))
        return job_id, True
    if job_data is not None and (origin == "user_supplied" or existing["job_data"] is None):
        db.execute(
            "UPDATE jobs SET url=?, title=?, company=?, job_data=?, origin=?, origin_ref=? WHERE id=?",
            (*record, existing["id"]),
        )
    elif (title is not None and existing["title"] is None) or (company is not None and existing["company"] is None):
        fill_posting_labels(db, existing["id"], title, company)
    return existing["id"], False


def fill_posting_labels(db, job_id, title, company):
    db.execute("UPDATE jobs SET title=COALESCE(title, ?), company=COALESCE(company, ?) WHERE id=?",
               (title, company, job_id))


def add_alias(db, job_id, url):
    db.execute("INSERT OR IGNORE INTO job_keys VALUES (?, ?)", (identity(url), job_id))


def import_existing_runs(db, root):
    runs = root / "runs"
    if not runs.is_dir():
        return
    previous = []
    for folder in runs.iterdir():
        if not re.fullmatch(r"[0-9a-f]{32}", folder.name) or not folder.is_dir() or folder.is_symlink():
            continue
        try:
            meta, raw = engine.load_run(folder)
            source = meta["source"]
            if source["kind"] == "demo":
                continue
            data = raw.get("job_input.json")
            if data is not None:
                url = parse_job(decode_json(data, "job JSON"))["url"]
            else:
                url = source.get("url")
            if not is_public_url(url):
                continue
        except (InputError, OSError):
            continue
        previous.append((str(meta.get("created_at", "")), folder, url, data))
    for _, folder, url, data in sorted(previous):
        job_id, _ = register(db, url, "existing_run", job_data=data, origin_ref=folder.name)
        db.execute("INSERT INTO job_runs VALUES (?, ?, 1)", (folder.name, job_id))
        try:
            result = engine.report(folder)
            if result["stages"]["ingest"]["state"] == "passed":
                add_alias(db, job_id, engine.read_record(folder / "ingest/job.json")["url"])
        except (InputError, OSError):
            # Keep the run linked so its verification failure is visible in the queue.
            continue


def reconcile_reservations(db, root):
    # Call under the preparation lock so missing folders cannot belong to an active launch.
    for row in db.execute("SELECT run_id FROM job_runs WHERE published = 0").fetchall():
        run_id = row["run_id"]
        if (root / "runs" / run_id).is_dir():
            db.execute("UPDATE job_runs SET published = 1 WHERE run_id = ?", (run_id,))
        else:
            db.execute("DELETE FROM job_runs WHERE run_id = ?", (run_id,))


def select_job(db, job_id=None):
    if job_id is not None:
        job = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if job is None:
            raise InputError("Unknown job ID. Use queue list to see the recorded jobs.")
        return job
    return db.execute(
        """SELECT * FROM jobs WHERE NOT EXISTS
           (SELECT 1 FROM job_runs WHERE job_id = jobs.id) ORDER BY jobs.id LIMIT 1"""
    ).fetchone()


def list_jobs(db, root, state):
    rows = db.execute(
        """SELECT jobs.id, url, title, company, origin, origin_ref, added_at, run_id, published
           FROM jobs LEFT JOIN job_runs ON jobs.id = job_runs.job_id
           ORDER BY jobs.id, job_runs.rowid DESC"""
    ).fetchall()
    jobs = {}
    for row in rows:
        item = dict(row)
        published = item.pop("published")
        run_id = item["run_id"]
        prior = jobs.get(item["id"])
        folder = root / "runs" / run_id if run_id else None
        if prior and prior["state"] == "applied":
            continue
        if prior and prior["state"] != "queued" and (folder is None or not (folder / "submitted.json").is_file()):
            continue
        if folder is None or (not published and not folder.is_dir()):
            item.update(state="queued", run_id=None)
        else:
            try:
                result = engine.report(engine.run_folder(root, run_id))
                if result["portal_state"] == "candidate_confirmed_submission":
                    item["state"] = "applied"
                elif result["prepared"]:
                    item["state"] = "prepared"
                else:
                    item["state"] = ("failed" if any(stage["state"] == "failed"
                                                   for stage in result["stages"].values()) else "incomplete")
            except (InputError, OSError) as exc:
                item.update(state="failed", error=str(exc))
        if prior is None or item["state"] == "applied" or prior["state"] == "queued":
            jobs[item["id"]] = item
    return [item for item in jobs.values() if state is None or item["state"] == state]
