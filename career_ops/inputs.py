"""Validate local inputs and report actionable field paths."""

import json
import re
import tomllib
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlsplit

MAX_INPUT = 1_000_000


class InputError(ValueError):
    """A user input or prerequisite requires correction."""


def read_bytes(path, limit=MAX_INPUT):
    try:
        with path.open("rb") as source:
            data = source.read(limit + 1)
    except OSError as exc:
        raise InputError(f"{path.name}: cannot read this file. Check its location and permissions.") from exc
    if len(data) > limit:
        raise InputError(f"{path.name}: exceeds the {limit:,}-byte file limit.")
    return data


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError("JSON has a duplicate field name.")
        result[key] = value
    return result


def invalid_constant(_):
    raise InputError("JSON must use standard values. NaN and Infinity are invalid.")


def decode_json(data, label):
    try:
        return json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_keys,
                          parse_constant=invalid_constant)
    except json.JSONDecodeError as exc:
        raise InputError(f"{label}: invalid JSON at line {exc.lineno}, column {exc.colno}.") from exc
    except (UnicodeError, RecursionError, ValueError) as exc:
        detail = str(exc) if isinstance(exc, InputError) else "use valid UTF-8 JSON."
        raise InputError(f"{label}: {detail}") from exc


def is_public_url(value, *, allow_http=False):
    if not isinstance(value, str) or len(value) > 2048 or re.search(r"[\s\\\x00-\x1f\x7f]", value):
        return False
    try:
        value.encode("utf-8")
        url = urlsplit(value)
        host = (url.hostname or "").encode("idna").decode("ascii").lower()
        valid_port = url.port in (None, 80 if url.scheme == "http" else 443)
    except (ValueError, UnicodeError):
        return False
    labels = host.split(".")
    return (
        (url.scheme == "https" or (allow_http and url.scheme == "http")) and valid_port and not url.username and not url.password
        and "@" not in url.netloc and len(labels) > 1
        and labels[-1] not in {"local", "localhost", "internal", "test", "invalid", "onion", "lan"}
        and any(c.isalpha() for c in labels[-1])
        and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels)
    )


class Fields:
    def __init__(self, label):
        self.label = label
        self.errors = []

    def issue(self, path, message):
        self.errors.append(f"{self.label}{path}: {message}")

    def done(self, value):
        if self.errors:
            raise InputError("\n".join(self.errors))
        return value

    def obj(self, value, path, allowed):
        if not isinstance(value, dict):
            self.issue(path, "provide an object.")
            return {}
        if value.keys() - allowed:
            self.issue(path, f"allowed fields are {', '.join(sorted(allowed))}.")
        return value

    def text(self, value, path, limit=500, multiline=False):
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            self.issue(path, f"provide text of 1 to {limit:,} characters.")
            return ""
        if any(unicodedata.category(c) in {"Cc", "Cs", "Cf"} and
               not (multiline and c in "\t\n\r") for c in value):
            self.issue(path, "remove control or invisible formatting characters.")
        trimmed = unicodedata.normalize("NFC", value.strip())
        if not multiline and len(trimmed.splitlines()) != 1:
            self.issue(path, "use a single line.")
        return trimmed

    def url(self, value, path):
        if not is_public_url(value):
            self.issue(path, "provide a public HTTPS URL without login credentials.")
            return ""
        return value

    def array(self, value, path, parse):
        if not isinstance(value, list) or len(value) > 250:
            self.issue(path, "provide an array with at most 250 items.")
            return []
        return [parse(item, f"{path}[{i}]") for i, item in enumerate(value)]


def parse_profile(data, label="resume/profile.json"):
    fields = Fields(label)
    groups = {"candidate", "summary", "skills", "experience", "education", "projects",
              "additional_sections", "answers"}
    source = fields.obj(data, "", groups | {"memory"})
    person = fields.obj(source.get("candidate"), ".candidate", {"name", "email", "phone", "links", "headline"})
    candidate = {
        "name": fields.text(person.get("name"), ".candidate.name", 120),
        "email": fields.text(person.get("email"), ".candidate.email", 254),
        "links": fields.array(person.get("links", []), ".candidate.links", fields.url),
    }
    if candidate["email"] and not re.fullmatch(r"[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+", candidate["email"]):
        fields.issue(".candidate.email", "give your email address in name@example.com format.")
    if "phone" in person:
        phone = fields.text(person["phone"], ".candidate.phone", 40)
        if not re.fullmatch(r"\+?[0-9 ().-]+", phone) or not 7 <= sum(c.isdigit() for c in phone) <= 15:
            fields.issue(".candidate.phone", "use 7 to 15 digits with optional international prefix and spacing.")
        candidate["phone"] = phone
    if "headline" in person:
        candidate["headline"] = fields.text(person["headline"], ".candidate.headline", 160)

    def entries(group, required, optional=(), bullets=False, url=False):
        allowed = set(required) | set(optional)
        if bullets:
            allowed.add("bullets")
        if url:
            allowed.add("url")

        def parse(item, path):
            item = fields.obj(item, path, allowed)
            result = {key: fields.text(item.get(key), f"{path}.{key}") for key in required}
            result.update({key: fields.text(item[key], f"{path}.{key}") for key in optional if key in item})
            if bullets:
                result["bullets"] = fields.array(item.get("bullets", []), f"{path}.bullets", fields.text)
            if url and "url" in item:
                result["url"] = fields.url(item["url"], f"{path}.url")
            return result

        return fields.array(source.get(group, []), f".{group}", parse)

    def section(item, path):
        item = fields.obj(item, path, {"heading", "lines"})
        lines = fields.array(item.get("lines"), f"{path}.lines", fields.text)
        if not lines:
            fields.issue(f"{path}.lines", "add at least one confirmed line.")
        return {"heading": fields.text(item.get("heading"), f"{path}.heading", 120), "lines": lines}

    result = {
        "candidate": candidate,
        "skills": fields.array(source.get("skills", []), ".skills", lambda v, p: fields.text(v, p, 80)),
        "experience": entries("experience", ("title", "organization", "dates", "kind"), bullets=True),
        "education": entries("education", ("degree", "institution", "dates"), ("status",), bullets=True),
        "projects": entries("projects", ("name", "kind"), bullets=True, url=True),
        "additional_sections": fields.array(source.get("additional_sections", []), ".additional_sections", section),
        "answers": entries("answers", ("question", "answer")),
    }
    if "summary" in source:
        result["summary"] = fields.text(source["summary"], ".summary", 1500)
    if not any(result.get(group) for group in groups - {"candidate", "answers"}):
        fields.issue("", "add at least one confirmed resume section. See resume/README.md.")
    if len({item["question"] for item in result["answers"]}) != len(result["answers"]):
        fields.issue(".answers", "use each exact question only once.")
    if "memory" in source:
        preference_keys = {"notes", "keep_skills", "omit_skills", "keep_projects", "omit_projects"}
        memory = fields.obj(source["memory"], ".memory", preference_keys)
        preferences = {
            "notes": fields.array(memory.get("notes", []), ".memory.notes",
                                  lambda value, path: fields.text(value, path, 1500, multiline=True)),
        }
        names = {"skills": result["skills"], "projects": [item["name"] for item in result["projects"]]}
        for group, available in names.items():
            for action in ("keep", "omit"):
                key = f"{action}_{group}"
                path = f".memory.{key}"
                selected = fields.array(memory.get(key, []), path, fields.text)
                if len(selected) != len(set(selected)) or any(available.count(item) != 1 for item in selected):
                    fields.issue(path, "use distinct names that each match exactly one saved item.")
                preferences[key] = selected
            if set(preferences[f"keep_{group}"]) & set(preferences[f"omit_{group}"]):
                fields.issue(f".memory.omit_{group}", "an item cannot be both kept and omitted.")
        has_other_sections = any(result.get(group) for group in ("summary", "experience", "education", "additional_sections"))
        has_visible_items = any(set(available) - set(preferences[f"omit_{group}"]) for group, available in names.items())
        if any(names.values()) and not (has_other_sections or has_visible_items):
            fields.issue(".memory", "leave at least one confirmed resume section visible.")
        result["memory"] = preferences
    return fields.done(result)


def parse_job(data, label="job JSON"):
    fields = Fields(label)
    source = fields.obj(data, "", {"title", "company", "url", "description", "location", "keywords", "questions"})

    def question(item, path):
        item = fields.obj(item, path, {"id", "question"})
        identifier = fields.text(item.get("id"), f"{path}.id", 80)
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", identifier):
            fields.issue(f"{path}.id", "use letters, digits, hyphens, or underscores.")
        return {"id": identifier, "question": fields.text(item.get("question"), f"{path}.question")}

    job = {
        "title": fields.text(source.get("title"), ".title", 160),
        "company": fields.text(source.get("company"), ".company", 160),
        "url": fields.url(source.get("url"), ".url"),
        "description": fields.text(source.get("description"), ".description", 100_000, multiline=True),
        "keywords": fields.array(source.get("keywords", []), ".keywords", lambda v, p: fields.text(v, p, 80)),
        "questions": fields.array(source.get("questions", []), ".questions", question),
    }
    if "location" in source:
        job["location"] = fields.text(source["location"], ".location", 200)
    if len({item["id"] for item in job["questions"]}) != len(job["questions"]):
        fields.issue(".questions", "use unique question IDs.")
    return fields.done(job)


@dataclass(frozen=True)
class Settings:
    tailoring: str = "preserve"
    max_pages: int = 2
    paper: str = "a4"
    contacts: str = "off"
    outreach_draft: bool = False
    outreach_send: bool = False

    def as_dict(self):
        return asdict(self)


def parse_settings(data):
    label = "settings.toml"
    try:
        source = tomllib.loads(data.decode("utf-8-sig"))
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise InputError(f"{label}: invalid TOML. Compare it with examples/settings.toml.") from exc
    fields = Fields(label)
    defaults = Settings().as_dict()
    fields.obj(source, "", set(defaults))
    config = defaults | source
    choices = {
        "tailoring": ("preserve", "reorder", "select"),
        "max_pages": (1, 2),
        "paper": ("a4", "letter"),
        "contacts": ("off", "firecrawl"),
        "outreach_draft": (True, False),
        "outreach_send": (True, False),
    }
    for key, values in choices.items():
        if type(config[key]) is not type(values[0]) or config[key] not in values:
            fields.issue(f".{key}", f"choose {' or '.join(str(value).lower() for value in values)}.")
    fields.done(config)
    if config["outreach_send"]:
        config.update(contacts="firecrawl", outreach_draft=True)
    return Settings(**config)


def local_inputs(root: Path):
    return {
        "profile.json": root / "resume" / "profile.json",
        "settings.toml": root / "settings.toml",
        "font.ttf": root / "resume" / "font.ttf",
    }
