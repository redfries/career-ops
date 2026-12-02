# Audit of the original application workflow

The audit follows the original operating procedure, integration guide, regression
reports, active orchestrator, stage workers, and provider boundaries. The public
implementation starts from a clean history and uses synthetic fixtures.

| Original stage | Inputs and gates observed | Public decision |
|---|---|---|
| Ingestion (`job_link_intake.py`, orchestrator) | Existing SQLite job or Firecrawl URL scrape, page evidence, title/employer/location and description checks. Structured extraction included a model-assisted provider format. | Accept a checked job JSON or parse the employer's JobPosting JSON-LD directly. Retain the source entry and stop on ambiguous or unsupported pages. |
| Taxonomy (`tsenta_ats_engine.py`) | Job text and AI/ML-specific keyword taxonomy. | Compare literal terms from the posting and user skills. An employer requirement, preference, or pass probability needs human interpretation. |
| Resume (`tsenta_ats_engine.py`, `provenance.py`) | Canonical profile, personal LaTeX template and fonts, Tectonic, named-project ranking rules and a strict two-page assertion. Older mode inputs were accepted with no effect. | Require every user to supply `resume/profile.json`. Validate active tailoring choices, use generic ranking and render a portable PDF without LaTeX. |
| Review (`adversarial_reviewer.py`) | Deterministic lint, source comparison and candidate-specific rules. Some legacy text replacement paths could change meaning. | Check exact reconstruction under the chosen policy. Candidate wording and factual additions remain controlled by the profile. |
| PDF verification (`verify_ats_pdf.py`) | PyMuPDF extraction, two pages, contact/date checks and region-specific term policy. | Use pypdf to compare the entire text layer to expected content, keep an explicit maximum page count, and report literal keyword counts as term lists. |
| Contact research (orchestrator) | Firecrawl search, employer queries and possible MX heuristics. A provider failure is distinct from an empty search. | Keep source links as unverified leads; on failure fix the provider or start a fresh run with contacts off. |
| Package (`provenance.py`) | Canonical screening draft and evidence pointers. Unknown fields remain unresolved. | Match exact question text against user-confirmed answers and expose unresolved fields. |
| Outreach (`send_resend_email.py`) | Optional authorized Resend action, checked bundle, recipient and durable intent. Legacy defaults included personal sender and reply-to data. | The prepared run provides a draft. A public contact source and approval of an exact preview precede Resend sending. |
| Handoff (orchestrator and application service) | Run receipts, artifacts and a tracker workflow. Portal submission is performed by the candidate. | Report the accepted run and offer local recording of a confirmed submission. |

The original workflow also had isolated workers, parallel contact/resume work,
a serial mode and optional MCP transport. The public engine uses serial stages,
atomic receipts and a single CLI so setup and recovery work with the same
commands across coding agents. Existing tracker data and old checkpoints stay
in the original system. Users can transfer facts to the new format from their
own sources.

## Provider inventory from the original checkout

| Where it appeared | Prerequisites | Status in the public engine |
|---|---|---|
| Known-link intake and contact research | `FIRECRAWL_API_KEY`, network and provider credits | Optional, checked for the selected capability |
| Discovery scripts | `APIFY_API_TOKEN` for Apify and `FIRECRAWL_API_KEY` for selected scrape scripts | Optional Apify discovery now imports Actor or dataset results into the local SQLite queue. [Apify token setup](https://docs.apify.com/integrations/api) |
| Historical Notion guidance | `NOTION_API_KEY` and `NOTION_DATABASE_ID` | No Notion dependency |
| Original checked outbound email | `RESEND_API_KEY`, sender and reply-to settings, explicit authorization | Optional sending uses local sender settings, the candidate's reply-to address, and their approval of the exact message. [Resend API key permissions](https://resend.com/changelog/new-api-key-permissions) |
| Renderer and PDF check | Personal LaTeX layout, Tectonic and PyMuPDF | Portable PDF dependencies plus an optional user-supplied font |
| Optional MCP host | Local Python process and additional MCP runtime | Same public CLI with any host that can invoke it |

Public docs and validation use the documented provider contracts.
[Firecrawl Scrape](https://docs.firecrawl.dev/api-reference/endpoint/scrape) ·
[Firecrawl Search](https://docs.firecrawl.dev/api-reference/endpoint/search)
