"""Import job postings from an Apify Actor or an existing dataset."""

from http.client import HTTPException
import json
import re
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from . import job_queue, providers
from .inputs import Fields, InputError, decode_json, is_public_url, parse_job, read_bytes

API = "https://api.apify.com/v2/"
TOKEN_HELP = "Set APIFY_API_TOKEN in the local .env file or process environment."
DEFAULT_FIELDS = {
    "url": ("jobUrl", "url", "link", "jobPostingUrl", "job_url"),
    "title": ("title", "jobTitle", "positionName"),
    "company": ("company.name", "companyName", "company", "hiringOrganization.name"),
    "description": ("descriptionText", "jobDescription", "description", "descriptionHtml"),
    "location": ("location", "jobLocation"),
}
PAGE_SIZE = 25


def credential(root):
    return providers.provider_credential(root, "APIFY_API_TOKEN", "Apify", TOKEN_HELP)


def request(path, token, payload=None, *, timeout=45, expect_items=True):
    try:
        body = json.dumps(payload, allow_nan=False).encode() if payload is not None else None
    except (ValueError, RecursionError) as exc:
        raise InputError("Actor input must contain finite, standard JSON values.") from exc
    req = Request(API + path, data=body, headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json",
    })
    try:
        with build_opener(providers.RefuseRedirect()).open(req, timeout=timeout) as response:
            data = response.read(providers.MAX_RESPONSE + 1)
            total = response.headers.get("X-Apify-Pagination-Total")
    except HTTPError as exc:
        status = exc.code
        exc.close()
        hint = {
            401: TOKEN_HELP, 403: "Check token permissions for this Actor or dataset.",
            402: "Check Apify usage and Actor pricing.", 429: "Check Apify rate limits.",
            408: "Check the run in Apify Console and import its dataset once complete.",
        }.get(status, "Check the Actor input, run status, or dataset ID in Apify Console.")
        raise InputError(f"Apify returned HTTP {status}. {hint}") from exc
    except (OSError, HTTPException) as exc:
        raise InputError("Apify request was interrupted. Check the network and any Actor run in Apify Console.") from exc
    if len(data) > providers.MAX_RESPONSE:
        raise InputError("Apify response is too large. Import the run's dataset or reduce the Actor output.")
    rows = decode_json(data, "Apify response")
    if expect_items and not isinstance(rows, list):
        raise InputError("Apify did not return an array of dataset items.")
    return rows, int(total) if total and total.isascii() and total.isdigit() and len(total) < 20 else None


def probe(token):
    result, _ = request("users/me", token, expect_items=False)
    account = result.get("data") if isinstance(result, dict) else None
    if not isinstance(account, dict) or not isinstance(account.get("id"), str):
        raise InputError("Apify did not confirm an authenticated account.")


def batches(dataset, actor, payload, token):
    if actor:
        rows, total = request(f"actors/{actor}/run-sync-get-dataset-items?format=json",
                              token, payload, timeout=315)
        if total is not None and len(rows) != total:
            raise InputError("Apify returned part of the Actor dataset. Use discover --dataset to import it.")
        yield rows
        return
    offset = 0
    while True:
        query = urlencode({"format": "json", "limit": PAGE_SIZE, "offset": offset})
        rows, total = request(f"datasets/{dataset}/items?{query}", token)
        yield rows
        offset += len(rows)
        if not rows or (total is not None and offset >= total) or (total is None and len(rows) < PAGE_SIZE):
            break


def mapped_text(row, paths, *, validator=None):
    for path in paths:
        value = row
        for part in path.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        if isinstance(value, str):
            value = value.strip()
            if value and (validator is None or validator(value)):
                return value
    return None


def normalize(row, fields):
    url = mapped_text(row, fields["url"], validator=is_public_url)
    if url is None:
        return None
    job = {"url": url, **{name: mapped_text(row, paths) for name, paths in fields.items() if name != "url"}}
    for name, limit in (("title", 160), ("company", 160), ("location", 200)):
        validator = Fields("Apify item")
        value = validator.text(job[name], name, limit)
        job[name] = value if not validator.errors else None
    description = job["description"]
    if description and re.search(r"</?(?:p|div|li|br|span|ul|ol|strong|h[1-6])\b", description, re.I):
        parser = providers.DescriptionText()
        try:
            parser.feed(description)
            parser.close()
            job["description"] = "\n".join(line.strip() for line in "".join(parser.parts).splitlines() if line.strip())
        except AssertionError:
            job["description"] = None
    data = None
    try:
        checked = parse_job({name: value for name, value in job.items() if value is not None}, "Apify item")
        data = json.dumps(checked, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (InputError, UnicodeError):
        # A valid link can still go through the usual Firecrawl or manual intake.
        pass
    return job["url"], job["title"], job["company"], data


def discover(root, args):
    actor, dataset = args.actor, args.dataset
    if actor:
        actor = actor.replace("/", "~")
        if not re.fullmatch(r"[A-Za-z0-9_-]+(?:~[A-Za-z0-9_-]+)?", actor):
            raise InputError("Use an Apify Actor ID or owner/actor name.")
    elif not re.fullmatch(r"[A-Za-z0-9_-]+(?:~[A-Za-z0-9_-]+)?", dataset):
        raise InputError("Use an Apify dataset ID or owner~dataset name.")
    if args.input and not actor:
        raise InputError("--input belongs with --actor.")
    payload = {}
    if args.input:
        payload = decode_json(read_bytes(root / args.input), "Actor input")
        if not isinstance(payload, dict):
            raise InputError("Actor input must be a JSON object.")
    fields = DEFAULT_FIELDS.copy()
    for name in fields:
        path = getattr(args, f"{name}_field")
        if path is not None:
            if any(not part.strip() for part in path.split(".")):
                raise InputError(f"--{name}-field needs a nonempty field path.")
            fields[name] = (path,)
    token = credential(root)
    origin_ref = f"dataset:{dataset}" if dataset else f"actor:{actor}"
    result = {"source": origin_ref, "received": 0, "added": 0, "duplicates": 0,
              "skipped_invalid_url": 0, "new_link_only": 0}
    try:
        with job_queue.database(root) as db:
            for rows in batches(dataset, actor, payload, token):
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    for row in rows:
                        result["received"] += 1
                        record = normalize(row, fields)
                        if record is None:
                            result["skipped_invalid_url"] += 1
                            continue
                        url, title, company, data = record
                        _, added = job_queue.register(db, url, "apify", job_data=data,
                                                      title=title, company=company, origin_ref=origin_ref)
                        result["added" if added else "duplicates"] += 1
                        result["new_link_only"] += int(added and data is None)
    except InputError as exc:
        return {**result, "error": str(exc)}, 1
    if result["received"] and result["skipped_invalid_url"] == result["received"]:
        return {**result, "error": "No items contained a public HTTPS posting URL. Check --url-field."}, 1
    return result, 0
