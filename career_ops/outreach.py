"""Review one public work contact and send one approved message through Resend."""

import datetime as dt
from email.errors import HeaderParseError
from email.headerregistry import Address
from http.client import HTTPException
import re
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from . import engine, providers, resume
from .inputs import Fields, InputError, decode_json, is_public_url, parse_job, parse_profile, parse_settings, read_bytes

KEY_HELP = "Set a sending key as RESEND_API_KEY in the local .env or environment."
SENDER_HELP = "Set RESEND_FROM_EMAIL to a mailbox on your verified Resend domain."
PREVIEW = "outreach_preview.json"
RECEIPT = "outreach_send.json"


def mailbox(value, label):
    if not value:
        raise InputError(f"{label}: provide one plain email address.")
    try:
        address = Address(addr_spec=value)
    except (ValueError, TypeError, HeaderParseError, IndexError) as exc:
        raise InputError(f"{label}: provide one plain email address.") from exc
    if (len(value) > 254 or not value.isascii() or address.addr_spec != value
            or not re.fullmatch(r"[A-Za-z0-9.!#$%&'+/=?^_`{|}~-]+", address.username)
            or not is_public_url(f"https://{address.domain}")):
        raise InputError(f"{label}: provide one plain email address on a public domain.")
    return value


def sender(root):
    return mailbox(providers.local_setting(root, "RESEND_FROM_EMAIL"), "RESEND_FROM_EMAIL")


def credential(root):
    key = providers.provider_credential(root, "RESEND_API_KEY", "Resend", KEY_HELP)
    if not key.startswith("re_"):
        raise InputError(f"Resend key is malformed. {KEY_HELP}")
    return key


def contact_input(data):
    fields = Fields("Contact file")
    source = fields.obj(data, "", {"name", "email", "source_url", "subject", "message"})
    contact = {
        "name": fields.text(source.get("name"), ".name", 160),
        "email": fields.text(source.get("email"), ".email", 254),
        "source_url": fields.url(source.get("source_url"), ".source_url"),
    }
    if "subject" in source:
        contact["subject"] = fields.text(source["subject"], ".subject", 200)
    if "message" in source:
        contact["message"] = fields.text(source["message"], ".message", 5000, multiline=True)
    fields.done(contact)
    mailbox(contact["email"], "Contact file.email")
    return contact


def verified_run(folder):
    result = engine.report(folder)
    if not result["prepared"]:
        raise InputError("Complete preparation and verify the run before reviewing outreach.")
    meta, raw = engine.load_run(folder)
    if not parse_settings(raw["settings.toml"]).outreach_send:
        raise InputError("Enable outreach_send in settings.toml and prepare a fresh run.")
    return meta, raw


def preview(root, folder, contact_file):
    with engine.locked(folder):
        meta, raw = verified_run(folder)
        if (folder / RECEIPT).exists():
            raise InputError("This run already has an outreach send record. Check its status.")
        contact = contact_input(decode_json(read_bytes(contact_file), "Contact file"))
        from_email = sender(root)
        credential(root)
        candidate = parse_profile(decode_json(raw["profile.json"], "Profile"))["candidate"]
        reply_to = mailbox(candidate["email"], "resume/profile.json.candidate.email")
        page, public_url = providers.contact_page(contact["source_url"], providers.credential(root))
        # A separate human check still establishes the person's current role and their relation to the vacancy.
        email_pattern = r"(?<![\w.@+-])" + re.escape(contact["email"]) + r"(?![\w@+-]|\.[\w.-])"
        email_match = re.search(email_pattern, page, re.I)
        if not resume.phrase_in(contact["name"], page) or email_match is None:
            raise InputError("The public source must show both the contact's name and exact work email.")
        context = " ".join(page[max(0, email_match.start() - 100):email_match.end() + 100].split())
        job = parse_job(engine.read_record(folder / "ingest/job.json"))
        draft = read_bytes(folder / "outreach/outreach_draft.txt").decode("utf-8")
        message = contact.get("message", draft.replace("Hello,", f"Hello {contact['name']},", 1).strip())
        record = {
            "run_sha256": engine.digest(engine.encoded(meta)),
            "contact": {"name": contact["name"], "source_url": public_url,
                        "check": "public_page_contains_name_and_email", "email_context": context},
            "email": {"from": from_email, "to": [contact["email"]], "reply_to": reply_to,
                      "subject": contact.get("subject", f"Interest in {job['title']}"), "text": message},
        }
        data = engine.encoded(record)
        engine.write_atomic(folder / PREVIEW, data)
        return {**record, "approval_sha256": engine.digest(data), "outreach_state": "awaiting_approval"}


def send_request(payload, key, idempotency_key):
    request = Request("https://api.resend.com/emails", data=engine.encoded(payload), headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json",
        "Idempotency-Key": idempotency_key, "User-Agent": "career-ops",
    })
    try:
        with build_opener(providers.RefuseRedirect()).open(request, timeout=30) as response:
            data = response.read(32_769)
    except HTTPError as exc:
        status = exc.code
        exc.close()
        raise InputError(f"Resend returned HTTP {status}. Check the sender, permissions and email in Resend.") from exc
    except (OSError, HTTPException) as exc:
        raise InputError("Resend did not return a confirmed response. Retry the same approval within 24 hours.") from exc
    if len(data) > 32_768:
        raise InputError("Resend returned an oversized response. Check the send in Resend.")
    result = decode_json(data, "Resend response")
    message_id = result.get("id") if isinstance(result, dict) else None
    if not isinstance(message_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", message_id):
        raise InputError("Resend did not return a message ID. Check the send in Resend.")
    return message_id


def recorded_state(folder, meta):
    path = folder / RECEIPT
    if not path.exists():
        return None
    receipt = engine.read_record(path)
    if (not isinstance(receipt, dict) or receipt.get("run_sha256") != engine.digest(engine.encoded(meta))
            or receipt.get("state") not in ("pending", "accepted")
            or not isinstance(receipt.get("approval_sha256"), str)
            or (receipt["state"] == "accepted" and not isinstance(receipt.get("message_id"), str))):
        raise InputError("Invalid local outreach send record. Check this message in Resend.")
    return receipt


def send(root, folder, approval):
    with engine.locked(folder):
        meta, _ = verified_run(folder)
        if not (folder / PREVIEW).is_file():
            raise InputError("Create an outreach preview and approve the exact email first.")
        data = read_bytes(folder / PREVIEW)
        if engine.digest(data) != approval:
            raise InputError("Approval does not match the current preview. Review the exact email and use its SHA.")
        record = decode_json(data, "Outreach preview")
        run_hash = engine.digest(engine.encoded(meta))
        if not isinstance(record, dict) or record.get("run_sha256") != run_hash:
            raise InputError("Outreach preview belongs to another run.")
        payload = record.get("email")
        if not isinstance(payload, dict) or set(payload) != {"from", "reply_to", "to", "subject", "text"}:
            raise InputError("Invalid email preview. Create and review a new preview.")
        receipt = recorded_state(folder, meta)
        if receipt:
            if receipt["approval_sha256"] != approval:
                raise InputError("This run already has a send record for a different approval.")
            if receipt["state"] == "accepted":
                return receipt
            try:
                started = dt.datetime.fromisoformat(receipt["started_at"])
                age = engine.now() - started
            except (TypeError, ValueError, KeyError) as exc:
                raise InputError("Invalid send timestamp. Check this message in Resend.") from exc
            if not dt.timedelta(0) <= age < dt.timedelta(hours=24):
                raise InputError("The retry window closed. Check the previous send in Resend before taking action.")
        if payload["from"] != sender(root):
            raise InputError("The configured sender changed. Review a preview with the correct sender.")
        key = credential(root)
        if receipt is None:
            receipt = {"state": "pending", "run_sha256": run_hash, "approval_sha256": approval,
                       "started_at": engine.now().isoformat()}
            engine.write_atomic(folder / RECEIPT, engine.encoded(receipt))
        message_id = send_request(payload, key, f"career-ops/{approval}")
        receipt.update(state="accepted", message_id=message_id)
        engine.write_atomic(folder / RECEIPT, engine.encoded(receipt))
        return receipt
