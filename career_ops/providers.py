"""Known-link intake and optional contact leads through the Firecrawl REST API."""

import datetime as dt
from html.parser import HTMLParser
from http.client import HTTPException
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .inputs import InputError, invalid_constant, is_public_url, parse_job, read_bytes, unique_keys

KEY_HELP = ("Create a Firecrawl key at https://www.firecrawl.dev/app/api-keys and set "
            "FIRECRAWL_API_KEY in .env or the process environment.")
API = "https://api.firecrawl.dev/v2/"
MAX_RESPONSE = 8_000_000
MANUAL = "Copy the verified job details into jobs/job.json and run prepare --job jobs/job.json."


def credential(root):
    return provider_credential(root, "FIRECRAWL_API_KEY", "Firecrawl", KEY_HELP)


def provider_credential(root, name, provider, help_text):
    value = local_setting(root, name)
    if not re.fullmatch(r"[A-Za-z0-9_-]{12,200}", value) or "your_" in value.lower():
        raise InputError(f"{provider} credential missing or malformed. {help_text}")
    return value


def local_setting(root, name):
    value = os.environ.get(name)
    if value is None and (root / ".env").exists():
        try:
            lines = read_bytes(root / ".env", 32_768).decode("utf-8-sig").splitlines()
        except UnicodeError as exc:
            raise InputError(".env: save the file as UTF-8.") from exc
        values = [match.group(1).strip() for line in lines
                  if (match := re.fullmatch(rf"\s*{name}\s*=\s*(.*)", line))]
        if len(values) > 1:
            raise InputError(f".env: keep one {name} assignment.")
        value = values[0] if values else ""
    value = (value or "").strip()
    if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return value


class RefuseRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_api(action, payload, key):
    body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
    request = Request(API + action, data=body, method="POST", headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json",
    })
    try:
        with build_opener(RefuseRedirect()).open(request, timeout=45) as response:
            content = response.read(MAX_RESPONSE + 1)
    except HTTPError as exc:
        code = exc.code
        exc.close()
        if code in (401, 403):
            hint = KEY_HELP
        elif code in (402, 429):
            hint = "Check provider credits, plan, or rate limits and try again."
        else:
            hint = "Check the provider status or verify the posting manually."
        raise InputError(f"Firecrawl {action} returned HTTP {code}. {hint}") from exc
    except HTTPException as exc:
        raise InputError(f"Firecrawl {action} response was interrupted. Retry the operation.") from exc
    except (OSError, URLError) as exc:
        raise InputError(f"Firecrawl {action} could not connect. Check network access and retry.") from exc
    if len(content) > MAX_RESPONSE:
        raise InputError(f"Firecrawl {action} response exceeded the supported size.")
    try:
        result = json.loads(content, object_pairs_hook=unique_keys, parse_constant=invalid_constant)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise InputError(f"Firecrawl {action} returned invalid JSON.") from exc
    if not isinstance(result, dict) or result.get("success") is not True or not isinstance(result.get("data"), dict):
        raise InputError(f"Firecrawl {action} did not return a successful data response.")
    return result["data"]


def scrape(url, key):
    if not is_public_url(url):
        raise InputError("Posting URL: provide a public HTTPS job URL without login credentials.")
    result = request_api("scrape", {
        "url": url, "formats": ["rawHtml"], "onlyMainContent": False,
        "maxAge": 0, "timeout": 25_000,
    }, key)
    metadata = result.get("metadata")
    html = result.get("rawHtml")
    if (not isinstance(metadata, dict) or metadata.get("statusCode") != 200
            or not isinstance(html, str) or not html.strip()):
        raise InputError(f"Firecrawl did not return a usable HTTP 200 page. {MANUAL}")
    final_url = metadata.get("sourceURL") or metadata.get("url")
    if not is_public_url(final_url):
        raise InputError(f"Firecrawl did not identify a public source URL. {MANUAL}")
    return html, final_url


def search(query, key, limit=5):
    data = request_api("search", {"query": query, "sources": ["web"], "limit": limit, "timeout": 25_000}, key)
    rows = data.get("web")
    if not isinstance(rows, list):
        raise InputError("Firecrawl search returned an unexpected response. Retry or turn contact research off.")
    if any(not isinstance(row, dict) or not is_public_url(row.get("url"), allow_http=True) for row in rows):
        raise InputError("Firecrawl search returned malformed source links. Retry or turn contact research off.")
    return rows[:limit]


class StructuredData(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.inside = False
        self.documents = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.inside = (dict(attrs).get("type") or "").strip().lower() == "application/ld+json"

    def handle_data(self, data):
        if self.inside:
            try:
                self.documents.append(json.loads(data, object_pairs_hook=unique_keys, parse_constant=invalid_constant))
            except (ValueError, RecursionError):
                pass

    def handle_endtag(self, tag):
        if tag == "script":
            self.inside = False


def postings(documents):
    pending = list(reversed(documents))
    while pending:
        item = pending.pop()
        if isinstance(item, list):
            pending.extend(reversed(item))
        elif isinstance(item, dict):
            types = item.get("@type")
            if types == "JobPosting" or (isinstance(types, list) and "JobPosting" in types):
                yield item
            if isinstance(item.get("@graph"), list):
                pending.extend(reversed(item["@graph"]))


class DescriptionText(HTMLParser):
    blocks = {"br", "div", "h1", "h2", "h3", "li", "ol", "p", "section", "ul"}
    hidden_tags = {"script", "style", "template", "noscript"}
    void_tags = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
                 "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__()
        self.hidden = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        hidden_style = re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", attrs.get("style") or "", re.I)
        if (self.hidden or tag in self.hidden_tags or "hidden" in attrs or hidden_style
                or (attrs.get("aria-hidden") or "").lower() == "true"):
            if tag not in self.void_tags:
                self.hidden.append(tag)
        elif tag in self.blocks:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.hidden:
            if self.hidden[-1] == tag:
                self.hidden.pop()
        elif tag in self.blocks:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def extract_posting(html):
    parser = StructuredData()
    parser.feed(html)
    parser.close()
    candidates = list(postings(parser.documents))
    if len(candidates) != 1:
        raise InputError(f"Expected one unambiguous schema.org JobPosting in the page. {MANUAL}")
    return candidates[0]


def job_from_posting(entry, final_url, observed_at):
    description = entry.get("description")
    organization = entry.get("hiringOrganization")
    if not isinstance(description, str) or not isinstance(organization, dict):
        raise InputError(f"JobPosting is missing its description or hiring organization. {MANUAL}")

    expiry = entry.get("validThrough")
    if expiry is not None:
        try:
            if isinstance(expiry, str) and len(expiry) == 10:
                closed = dt.date.fromisoformat(expiry) < observed_at.date()
            else:
                timestamp = dt.datetime.fromisoformat(expiry)
                if timestamp.tzinfo is None:
                    raise ValueError
                closed = timestamp < observed_at
        except (ValueError, TypeError, OverflowError) as exc:
            raise InputError(f"JobPosting has an ambiguous closing date. {MANUAL}") from exc
        if closed:
            raise InputError("The employer's JobPosting closing date has passed.")

    text = DescriptionText()
    text.feed(description)
    text.close()
    company = organization.get("name")
    body = "\n".join(line.strip() for line in "".join(text.parts).splitlines() if line.strip())
    return parse_job({"title": entry.get("title"), "company": company,
                     "description": body, "url": final_url}, "JobPosting")


def observe_posting(url, key, observed_at):
    html, final_url = scrape(url, key)
    return {
        "method": "firecrawl_raw_html_jobposting",
        "requested_url": url,
        "source_url": final_url,
        "observed_at": observed_at.isoformat(),
        "jobposting": extract_posting(html),
    }


def observe_contacts(job, key):
    # Scope the request to posted company words. Avoid interpreting source punctuation as query operators.
    company = " ".join(re.findall(r"[^\W_]+", job["company"]))[:160]
    if not company:
        raise InputError("Contact search needs a company name with letters or digits.")
    query = f'"{company}" recruiter hiring careers talent acquisition contact'
    rows = search(query, key)
    return {"query": query, "rows": [
        {"url": row["url"], "title": row.get("title"), "description": row.get("description")}
        for row in rows
    ]}


def contact_leads(rows):
    leads = {}
    for row in rows:
        url = row["url"]
        title = row.get("title")
        title = title if isinstance(title, str) and title.strip() else None
        description = row.get("description")
        description = description.strip()[:600] if isinstance(description, str) else ""
        record = {"url": url, "title": title}
        if description:
            record["description"] = description
        rank = (title is None, title or "", not description, description)
        if url not in leads or rank < leads[url][0]:
            leads[url] = (rank, record)
    return {
        "verification": "unverified_search_leads",
        "leads": [leads[url][1] for url in sorted(leads)],
    }


def contact_page(url, key):
    result = request_api("scrape", {
        "url": url, "formats": ["markdown"], "onlyMainContent": False, "maxAge": 0, "timeout": 25_000,
    }, key)
    metadata = result.get("metadata")
    markdown = result.get("markdown")
    if not isinstance(metadata, dict) or metadata.get("statusCode") != 200 or not isinstance(markdown, str):
        raise InputError("Firecrawl could not read the public contact page. Supply a current HTTPS source.")
    final_url = metadata.get("sourceURL") or metadata.get("url")
    if not is_public_url(final_url):
        raise InputError("Firecrawl did not return a public HTTPS contact source.")
    return markdown, final_url


def probe(key, url_intake, contacts):
    checks = {}
    if url_intake:
        try:
            html, final_url = scrape("https://example.com/", key)
            if urlsplit(final_url).hostname != "example.com" or "Example Domain" not in html:
                raise InputError("Firecrawl scrape probe did not return the expected example page.")
            checks["firecrawl_scrape"] = None
        except InputError as exc:
            checks["firecrawl_scrape"] = str(exc)
    if contacts:
        try:
            search("IANA example domain", key, limit=1)
            checks["firecrawl_search"] = None
        except InputError as exc:
            checks["firecrawl_search"] = str(exc)
    return checks
