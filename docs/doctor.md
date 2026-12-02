# Doctor

Run the doctor from the project folder with the same Python interpreter you use
for preparation. It runs the local checks every time. It tries a small public
example for each requested Firecrawl capability after the local checks pass.

| What you want to check | Command |
|---|---|
| Start a session, create missing templates and check setup | `python -m career_ops` |
| Local setup and baseline resume | `python -m career_ops doctor` |
| Setup and the exact resume selection for a checked job file | `python -m career_ops doctor --job jobs/job.json` |
| Setup and the ability to fetch a public job URL | `python -m career_ops doctor --url` |
| Setup for a job already in the queue | `python -m career_ops doctor --queued JOB_ID` |
| Apify account access | `python -m career_ops doctor --apify` |
| Contact search, page fetching, and Resend setup | `python -m career_ops doctor --resend` |
| The engine with synthetic data only | `python -m career_ops demo` |

`doctor --url` tests Firecrawl on `https://example.com/`. The real posting is
fetched by `prepare --url <posting-url>` after preflight passes. When
`contacts = "firecrawl"` in `settings.toml`, every doctor invocation also checks
the search capability. Resend mode also enables contact search. The provider
tests may consume credits.

For URL intake with `select` or `reorder`, the `candidate_pdf` check is
marked skipped until the posting is available. The resume and PDF verification
stages then enforce the configured page limit and extracted text for that job.

## What the doctor checks

| JSON check | What can be missing or wrong | Exact fix |
|---|---|---|
| `dependencies` | Missing, mismatched, or unimportable `pypdf` or `reportlab`. The report names the library, installed version when available, and required version. | Use Python 3.11 or newer. Run `python -m pip install -r requirements.txt` in the same environment as the doctor. If the requirements file was edited, restore the version pins from the repository. |
| `run_storage` | A file occupies `runs/`, or the workspace cannot create, write, rename, read, or remove a temporary test file. | Move a file named `runs` to a different path. If the cause is permissions, use a writable clone or pass `--workspace /path/to/project` before the subcommand. |
| `profile` | Missing or invalid `resume/profile.json`, including any saved memory choices. Required fields are `candidate.name`, `candidate.email`, and a resume section. | Fill the indicated fields with confirmed facts. Keep or omit names must match exactly one saved skill or project. [Resume guide](../resume/README.md) · [Example](../examples/profile.json) |
| `settings` | Missing TOML, an unknown field, or an invalid value. | Compare `settings.toml` with the [example](../examples/settings.toml). Choose `preserve`, `reorder`, or `select` for `tailoring`, `1` or `2` for `max_pages`, `a4` or `letter` for `paper`, `off` or `firecrawl` for `contacts`, and a Boolean for each outreach setting. |
| `font_file` | The optional `resume/font.ttf` exists but cannot be read or exceeds the file limit. | Supply a readable static TrueType font you can embed, or move the file out of the resume folder to use the default font. The candidate PDF check validates glyph coverage and actual extraction. |
| `job_input` | The supplied job file is missing or invalid, or a `prepare --url` argument is malformed. | For a file, fill `title`, `company`, `url`, and `description` with verified posting details. A question takes a unique `id` and the exact `question` text. For a URL, use a public HTTPS employer posting link without login credentials. [Job file example](../examples/job.json) |
| `synthetic_example` | The bundled input files, run controller, or PDF runtime failed the synthetic run. The expected outcomes include one confirmed answer, one unresolved answer, two specific tailoring omissions, skipped contacts, and a passed outreach draft. | Run `python -m career_ops demo` and read the reported stage or evidence failure. Restore the examples if edited and reinstall the pinned dependencies if the failure points to the PDF runtime. Report a reproducible engine failure with the synthetic output. |
| `candidate_pdf` | The candidate’s PDF is too long, contains a line that cannot fit, needs an unsupported glyph, cannot be extracted, or differs from the expected text. | Follow the reported source field or page-limit error. Edit confirmed content, choose an allowed `max_pages`, or provide `resume/font.ttf` with the needed glyphs. Recheck with `--job` to preview job-specific selection. |
| `firecrawl_key` | The selected Firecrawl mode requires a key and the key is missing, malformed, or duplicated in `.env`. | Create a key in the [Firecrawl dashboard](https://www.firecrawl.dev/app/api-keys). Put one `FIRECRAWL_API_KEY=...` assignment in the project’s local `.env` or set the process environment variable. An existing environment variable takes precedence, including an empty one. |
| `firecrawl_scrape` | The public example could not be fetched or did not return the expected document. | For HTTP 401 or 403, verify the key and its access. For HTTP 402 or 429, check credits, plan, or rate limits. For connection errors, check network access. Rerun `doctor --url`. A verified job file works offline. |
| `firecrawl_search` | The example search failed or returned malformed data or source URLs. A valid empty list is accepted. | Resolve authentication, credits, or network issues as reported. Rerun the doctor, or set `contacts = "off"` if contact leads are outside this application’s scope. |
| `apify_token`, `apify_account` | The token is missing or malformed, or Apify could not confirm account access. | Set `APIFY_API_TOKEN` privately, check permissions, and rerun `doctor --apify`. This account check starts no Actor. |
| `resend_key`, `resend_sender`, `resend_reply_to` | The local settings lack a Resend sending key, sender mailbox, or reply-to mailbox. | Set `RESEND_API_KEY` and `RESEND_FROM_EMAIL` locally. Use your mailbox as the profile email. Check the key’s sending permission and sender domain in Resend. |

Apify is optional when preparing a posting you already have. Resend Doctor
checks the local setup and Firecrawl Search and Scrape. Resend validates the key and
sender on the first approved send. [Apify setup](../README.md#find-jobs-with-apify) ·
[Outreach setup](../README.md#send-an-outreach-email)

## Read the result

The CLI prints JSON with `ready` and a `checks` object. A `failed` check
contains `detail` and `fix`, and multiple invalid fields can appear in one
detail. A `skipped` check states whether the capability was disabled, had no
input, needs the fetched posting, or depended on a failed check. A synthetic pass shows the engine can
process its fixture. The candidate PDF and provider checks supply their own
evidence.

Exit 0 means the selected checks passed. Exit 1 means setup or execution failed.
On a failed preparation preflight, the same checks appear inside
`readiness.checks`, and the CLI returns before creating a run.

When reporting to a user, show each failed field or prerequisite and its fix.
Ask them to provide unknown facts and enter secrets locally. Rerun the doctor
after corrections. When it passes, state which path was checked and give the
matching `prepare --job` or `prepare --url` command.
