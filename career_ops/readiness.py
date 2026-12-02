"""Stand-alone readiness inspection and an isolated end-to-end example."""

from pathlib import Path
import tempfile

from . import apify, engine, outreach, providers, resume
from .inputs import InputError, decode_json, is_public_url, local_inputs, parse_job, parse_profile, parse_settings, read_bytes

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def smoke():
    raw = {
        "profile.json": read_bytes(EXAMPLES / "profile.json"),
        "job_input.json": read_bytes(EXAMPLES / "job.json"),
        "settings.toml": b'tailoring = "select"\noutreach_draft = true\n',
    }
    with tempfile.TemporaryDirectory(prefix="career-ops-") as work:
        folder, meta = engine.start_run(Path(work), raw, {"kind": "demo"},
                                        {"ready": True, "scope": "synthetic example"})
        with engine.locked(folder):
            result = engine.run_stages(folder, meta, raw)
        if not result["prepared"]:
            stage = next(name for name, state in result["stages"].items() if state["state"] == "failed")
            raise InputError(f"Synthetic example failed at {stage}. {result['stages'][stage]['error']}")
        handoff = result["handoff"]
        answers = engine.read_record(folder / "package" / "form_answers.json")
        expected_answers = [("portfolio", "https://example.com/portfolio", "/answers/0/answer"),
                            ("eligibility", None, None)]
        actual_answers = [(item["id"], item["answer"], item["source"]) for item in answers["answers"]]
        if (actual_answers != expected_answers or handoff["unresolved_ids"] != ["eligibility"]
                or handoff["omitted_source_paths"] != ["/skills/0", "/projects/0"]
                or result["stages"]["contacts"]["state"] != "skipped"
                or result["stages"]["outreach"]["state"] != "passed"):
            raise InputError("Synthetic evidence did not match the expected form answers, omissions or stage states.")
        return {"stages": result["stages"],
                "pages": engine.read_record(folder / "ats" / "pdf_verification.json")["pages"],
                "unresolved_ids": result["handoff"]["unresolved_ids"],
                "omitted_source_paths": result["handoff"]["omitted_source_paths"]}


def check_run_storage(root):
    runs = root / "runs"
    if runs.exists() and not runs.is_dir():
        raise InputError("runs/: a file occupies the application output directory.")
    parent = runs if runs.is_dir() else root
    try:
        with tempfile.TemporaryDirectory(dir=parent, prefix=".career-ops-check-") as directory:
            folder = Path(directory)
            engine.write_atomic(folder / "check.json", engine.encoded({"writable": True}))
            if engine.read_record(folder / "check.json") != {"writable": True}:
                raise InputError("runs/: write verification returned unexpected data.")
    except OSError as exc:
        raise InputError("runs/: the workspace could not create, write, rename or remove a test file.") from exc


def inspect(root, job_file=None, url_intake=False, posting_url=None, job_data=None,
            check_apify=False, check_resend=False):
    checks = {}
    raw = {}

    def check(name, action, fix):
        try:
            value = action()
        except (InputError, OSError) as exc:
            checks[name] = {"state": "failed", "detail": str(exc) if isinstance(exc, InputError)
                            else "A local file or directory could not be used.", "fix": fix}
            return None
        checks[name] = {"state": "passed"}
        return value

    def skip(name, reason):
        checks[name] = {"state": "skipped", "detail": reason}

    def read_input(name, path, limit):
        raw[name] = read_bytes(path, limit)
        return raw[name]

    def check_profile():
        data = read_input("profile.json", inputs["profile.json"], 1_000_000)
        return parse_profile(decode_json(data, "resume/profile.json"))

    def check_settings():
        return parse_settings(read_input("settings.toml", inputs["settings.toml"], 32_768))

    dependencies = check("dependencies", engine.ensure_dependencies,
                         "Install with python -m pip install -r requirements.txt.")
    check("run_storage", lambda: check_run_storage(root),
          "Move a file named runs out of the way, or choose a writable workspace with --workspace.")
    inputs = local_inputs(root)
    profile = check("profile", check_profile, "Run init and fill resume/profile.json using resume/README.md.")
    if profile is not None:
        checks["profile"]["memory"] = {name: len(values) for name, values in profile.get("memory", {}).items()}
    settings = check("settings", check_settings, "Run init and review settings.toml against examples/settings.toml.")
    if settings is not None:
        checks["settings"]["active"] = settings.as_dict()
    font = None
    if inputs["font.ttf"].exists():
        font = check("font_file", lambda: read_input("font.ttf", inputs["font.ttf"], 12_000_000),
                     "Provide a static TrueType font at resume/font.ttf or use the default font.")
    else:
        skip("font_file", "No custom font selected. The default uses Windows-1252 glyphs.")

    def check_job():
        raw["job_input.json"] = job_data if job_data is not None else read_bytes(job_file)
        return parse_job(decode_json(raw["job_input.json"], "job JSON"))

    def check_url():
        if not is_public_url(posting_url):
            raise InputError("Posting URL: use a public HTTPS job URL without login credentials.")

    job = None
    if job_file is not None or job_data is not None:
        job = check("job_input", check_job, "Copy verified posting details into the job file using examples/job.json.")
    elif posting_url is not None:
        check("job_input", check_url, "Use the employer's posting link or provide a checked job file.")
    else:
        skip("job_input", "No specific posting supplied for this readiness check.")

    use_resend = check_resend or (settings is not None and settings.outreach_send)
    contacts = use_resend or (settings is not None and settings.contacts == "firecrawl")
    use_scrape = url_intake or use_resend
    key = None
    if use_scrape or contacts:
        key = check("firecrawl_key", lambda: providers.credential(root), providers.KEY_HELP)
    else:
        skip("firecrawl_key", "Neither URL intake nor Firecrawl contact research was selected.")

    if use_resend:
        check("resend_key", lambda: outreach.credential(root), outreach.KEY_HELP)
        check("resend_sender", lambda: outreach.sender(root), outreach.SENDER_HELP)
        if checks["resend_key"]["state"] == "passed" and checks["resend_sender"]["state"] == "passed":
            checks["resend_sender"]["detail"] = "Local settings passed. Check domain verification in Resend."
        if profile:
            check("resend_reply_to", lambda: outreach.mailbox(profile["candidate"]["email"], "candidate.email"),
                  "Use a plain reply-to mailbox in resume/profile.json.candidate.email.")
        else:
            skip("resend_reply_to", "Fix the profile first.")
    else:
        for name in ("resend_key", "resend_sender", "resend_reply_to"):
            skip(name, "Resend outreach is off.")

    if check_apify:
        token = check("apify_token", lambda: apify.credential(root), apify.TOKEN_HELP)
        if token:
            check("apify_account", lambda: apify.probe(token), "Check the Apify token, permissions and network.")
        else:
            skip("apify_account", "Set the Apify token first.")
    else:
        skip("apify_token", "Select doctor --apify to check discovery access.")
        skip("apify_account", "Apify discovery was not selected.")

    if dependencies:
        checks["dependencies"]["versions"] = dependencies
        example = check("synthetic_example", smoke, "Check requirements.txt and the example files, then run demo.")
        if example:
            checks["synthetic_example"]["evidence"] = example
    else:
        skip("synthetic_example", "Install PDF dependencies first.")

    def own_resume():
        terms = resume.taxonomy(job, profile)["terms"] if job is not None else []
        draft = resume.compose(profile, terms, settings)
        pdf = resume.render_pdf(draft, settings, font)
        return resume.verify_pdf(pdf, draft, settings, terms)["pages"]

    if url_intake and settings and settings.tailoring in ("select", "reorder"):
        skip("candidate_pdf", "Job-specific layout will be rendered and verified after URL intake.")
    elif dependencies and profile and settings and checks["font_file"]["state"] != "failed":
        pages = check("candidate_pdf", own_resume, "Use the PDF error to correct the indicated resume or settings field.")
        if pages:
            checks["candidate_pdf"]["pages"] = pages
            checks["candidate_pdf"]["scope"] = "supplied job" if job else "baseline without a job"
    else:
        skip("candidate_pdf", "Fix the dependency, profile, settings or font check first.")

    provider_results = {}
    if key and all(item["state"] != "failed" for item in checks.values()):
        provider_results = providers.probe(key, use_scrape, contacts)

    for name, selected in (("firecrawl_scrape", use_scrape), ("firecrawl_search", contacts)):
        if name in provider_results:
            error = provider_results[name]
            checks[name] = ({"state": "failed", "detail": error,
                             "fix": "Fix the Firecrawl error and rerun doctor."}
                            if error else {"state": "passed"})
        elif selected:
            skip(name, "Fix the failed local or credential checks to run the live example.")
        else:
            skip(name, "This provider operation is disabled for this check.")

    return {"ready": all(item["state"] != "failed" for item in checks.values()),
            "checks": checks}, raw, key
