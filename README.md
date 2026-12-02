# Career Ops

Career Ops turns your resume details and a job posting into a resume PDF and a list of application answers. You review the files, fill in any missing answers, and submit through the employer’s website.

**Every new job starts from the same file, `resume/profile.json`.** Update that file when your experience changes. Each application gets its own folder and PDF.

```text
resume/profile.json
  ├── + Job A posting → check inputs → prepare → Job A folder → review and submit
  └── + Job B posting → check inputs → prepare → Job B folder → review and submit
```

[Requirements](#requirements) · [First application](#prepare-your-first-application) · [Doctor checks](#how-doctor-works) · [Firecrawl setup](#firecrawl-setup) · [Agent guide](#for-coding-agents)

## Requirements

**For a first application, all you need is Python, the two PDF libraries installed in step 1, your resume details, and one job posting.** Copy the posting into the job file and leave contact search switched off. This path works offline after installation. Your personal inputs, settings, key file, and results belong in the Git-ignored paths created by setup.

| What you want to do | What you supply | API key and internet during preparation |
| --- | --- | --- |
| Prepare from a job file | `resume/profile.json` and a filled `jobs/job.json` | None with the default `contacts = "off"` |
| Prepare from a job link | Your profile and one public HTTPS employer posting URL | Firecrawl key and internet for **Scrape** |
| Look for employer contact pages | Either job input above, plus `contacts = "firecrawl"` in `settings.toml` | Same Firecrawl key and internet for **Search** |
| Try the example before entering your details | The example files included with the project | None. Run `python -m career_ops demo` with the project’s Python. |

### Which apps do what?

| App or tool | What it does in this project | What you need |
| --- | --- | --- |
| <img src="docs/icons/python.png" width="24" height="24" alt=""> **Python** | Runs Doctor, validates the input files, and prepares each application on your computer. | Python **3.11 or newer** and a folder where you can create, rename, read, and remove files. |
| **ReportLab** and **pypdf** | ReportLab writes the PDF. pypdf opens it and reads every page back to check the text. | `reportlab==5.0.0` and `pypdf==6.14.2` in the same Python environment. The install command below installs both. |
| <img src="docs/icons/firecrawl.png" width="24" height="24" alt=""> **Firecrawl** | **Scrape** reads a job link you supply. **Search** looks up contact pages for that employer when enabled. | `FIRECRAWL_API_KEY` for the selected online feature, network access, and an account with access and available credits. This is the only provider key the current engine reads. |
| **Local keyword matching** | Checks for terms you entered and skills mentioned literally in the posting. The PDF report lists which terms appeared and which were absent. | The profile and job text. There is no score to configure or external scoring service to connect. |

**Looking for the Apify setup?** The earlier workflow used Apify to discover vacancies. This version begins when you bring a posting, so you can skip the Apify account and token.

<details>
<summary><strong>Apify, Notion, Resend, and AI services in older instructions</strong></summary>

| Service | Role in the earlier workflow | What to do in this version |
| --- | --- | --- |
| <img src="docs/icons/apify.png" width="24" height="24" alt=""> **Apify** | Separate discovery scripts used `APIFY_API_TOKEN` to find job links. | Bring one verified employer link or job file. If you already found a link through Apify, you can use it like any other employer link. Doctor has no Apify token check. |
| <img src="docs/icons/notion.png" width="24" height="24" alt=""> **Notion** | Older tracking guidance used `NOTION_API_KEY` and `NOTION_DATABASE_ID`. | Each application has a local folder under `runs/`. After you submit, you can record the submission locally. No Notion setup is required. |
| <img src="docs/icons/resend.jpg" width="24" height="24" alt=""> **Resend** | The earlier email workflow used `RESEND_API_KEY`, a sender, and a reply-to address. | An optional setting produces a text draft. You choose the recipient and send it yourself. No email credentials are required. |
| **Language models and older PDF tools** | Earlier code included model-assisted extraction and a personal LaTeX toolchain. | The engine reads the employer’s structured posting and builds the PDF locally. It requires neither a model API key nor a LaTeX installation. |

The service icons are from the organizations’ public profiles. [Source audit](docs/source-audit.md) · [Python](https://github.com/python) · [Firecrawl](https://github.com/firecrawl) · [Apify](https://github.com/apify) · [Notion](https://github.com/makenotion) · [Resend](https://github.com/resend)

</details>

## Prepare your first application

**Working with a coding agent?** Open this project in the agent and ask it to follow the project guide. You can use this prompt and then provide your job details. [Agent guide](AGENTS.md)

> Help me prepare an application for this job. Start from my master profile in `resume/profile.json`, tell me which details you need from me, and show me the finished PDF and unanswered questions.

### 1. Set up the project once

Install Python 3.11 or newer. Open a terminal in the folder that contains this README and `requirements.txt`. Run the three commands for your computer, one line at a time.

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m career_ops
```

**macOS or Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m career_ops
```

The last command creates your starter files and runs **Doctor**, the setup check. On a first run, `"ready": false` with a `profile` error is expected because the new profile is blank. Fill it in next. If another check fails, its `fix` field tells you what to do.

### 2. Fill in your profile and the job posting

Open these two files in a text editor. The filled examples show where the words, quotation marks, and brackets go.

| File | What to enter | Example |
| --- | --- | --- |
| `resume/profile.json` | Your name, email, and at least one section such as skills, experience, or education. If you already have a Word or PDF resume, copy its facts into these fields. | [Filled profile](examples/profile.json) · [Field guide](resume/README.md) |
| `jobs/job.json` | The job title, company, public posting link, and description. If the portal asks questions, copy their exact wording and give each a unique ID. | [Filled job file](examples/job.json) |

Store reusable screening answers in the profile’s optional `answers` list. Career Ops uses an answer when the question text matches exactly. You can leave a question for review.

<details>
<summary><strong>Exact fields and file limits</strong></summary>

| Profile field | Accepted content |
| --- | --- |
| `candidate` | Required `name` (up to 120 characters) and `email` (up to 254, such as `name@example.com`). Optional `headline` (160), `phone` (up to 40 characters with 7–15 digits), and `links` (public HTTPS URLs). |
| Resume content | Include at least one of `summary` (up to 1,500 characters), `skills` (80 per skill), `experience`, `education`, `projects`, or `additional_sections`. Contact details and screening answers alone leave the resume empty. |
| `experience` | Each entry needs `title`, `organization`, `kind`, and `dates`. Add optional `bullets`. Use the actual kind of work, such as an internship or volunteer role. |
| `education` | Each entry needs `degree`, `institution`, and `dates`. Optional fields are `status` and `bullets`. |
| `projects` | Each entry needs `name` and `kind`. Optional fields are `url` and `bullets`. |
| `additional_sections` | Each section needs a `heading` (up to 120 characters) and at least one entry in `lines`. |
| `answers` | Each entry needs a unique exact `question` and your confirmed `answer`, up to 500 characters each. These answers stay off the resume PDF. |

| Job field | Accepted content |
| --- | --- |
| Required | `title` and `company` (up to 160 characters each), a public HTTPS `url`, and `description` (up to 100,000 characters, multiple lines allowed). |
| Optional | `location` (200 characters), `keywords` (80 per term), and `questions`. Each question has a unique `id` of up to 80 letters, digits, hyphens, or underscores, plus the exact `question` text (up to 500 characters). |

Save both files as UTF-8 JSON. Each file can contain up to 1,000,000 bytes. Arrays can contain up to 250 items each. Ordinary text fields and bullet points allow up to 500 characters unless a different limit appears above. Use one line per field except for the job description. Omit unknown optional text fields or use empty lists for unused sections. Doctor reports unrecognized or duplicate field names, invalid values, and the paths of fields to correct. Public URLs must fit within 2,048 characters and use a public hostname, the standard port, and no embedded login details.

</details>

### 3. Prepare the files

**Windows PowerShell**

```powershell
.\.venv\Scripts\python.exe -m career_ops prepare --job jobs/job.json
```

**macOS or Linux**

```sh
.venv/bin/python -m career_ops prepare --job jobs/job.json
```

Look for `"prepared": true`. The result gives a `run_id` for this application and a `folder` you can open. If it says `"prepared": false`, read the failed check or stage. [Checks and fixes](docs/doctor.md) · [Recovery for an interrupted run](docs/pipeline.md#recovery)

### 4. Review and submit

Open the folder printed by the command. Inside it, you’ll find these files.

| File inside the application folder | What to check |
| --- | --- |
| `resume/resume.pdf` | Open the PDF you will upload. Review your wording and layout. |
| `package/form_answers.json` | Review each answer. A value of `null` means you still need to answer that question. |
| `cockpit/handoff.json` | Find the employer’s link, unanswered question IDs, omitted resume items, and paths to any optional draft or contact leads. Verify leads yourself. |
| `ats/pdf_verification.json` | See the page count, the check that the PDF text matches your resume, and any matching job keywords. |

Check the live portal for additional questions even if the unanswered list is empty. Submit the application yourself. For your **next job**, update `jobs/job.json` and repeat step 3. The new run reads your current master profile and saves its own results under `runs/`.

## How Doctor works

Doctor is the check that runs before an application folder is created. It reads your files, tries the work they require, and reports **which check passed, failed, or was skipped**. It can report several problems at once.

```text
Your computer           → libraries load and the output folder is writable
Your input files        → profile, settings, optional font, job file or link
Bundled example         → a complete practice application produces the expected files
Your own resume         → PDF fits and its text can be read back correctly
Selected online feature → key format, then a sample fetch, search, or both
Doctor report           → ready to prepare, or named checks with fixes
```

### Choose the check to run

In the commands below, `python` means `.\.venv\Scripts\python.exe` on Windows or `.venv/bin/python` on macOS and Linux. Run them from the project folder.

| Command | What it checks or creates |
| --- | --- |
| `python -m career_ops` | Creates any missing starter files, keeps existing files, and checks baseline readiness. |
| `python -m career_ops init` | Creates missing templates only. Useful if a file is missing. |
| `python -m career_ops doctor` | Checks your local setup and renders a temporary baseline resume from your profile. |
| `python -m career_ops doctor --job jobs/job.json` | Also checks the supplied posting fields and tests your PDF with that job’s selection and order. |
| `python -m career_ops doctor --url` | Tests whether Firecrawl can fetch a known public page. This command takes no posting URL. |
| `python -m career_ops demo` | Runs the example with fictional data in a temporary folder. Use Doctor to check your own profile and selected provider features. |

With `contacts = "firecrawl"`, every Doctor invocation also selects the search check. Running `prepare` repeats the checks for the selected job input.

### All 11 Doctor checks, in order

The names in the first column are exactly what you’ll see in the command output.

| Check | What it tests | What to do if it fails or skips |
| --- | --- | --- |
| 1. `dependencies` | Checks the installed versions of pypdf and ReportLab against `requirements.txt`, then imports both. On a pass it reports the versions. | Run `python -m pip install -r requirements.txt` with the project’s Python. If the pins are missing or damaged, restore the project’s requirements file. |
| 2. `run_storage` | Creates a temporary directory, writes a file, renames it into place, reads it back, and cleans up. Uses `runs/` if it exists or the project folder if it doesn’t. | If a file named `runs` occupies the path, move that file aside. Use a writable project folder or select an existing writable workspace with `--workspace` before the command. |
| 3. `profile` | Reads `resume/profile.json` and checks the required candidate details, at least one resume section, and the format of all supplied fields. | Fill in the named fields with your own facts. For a missing template, run `init` first. |
| 4. `settings` | Reads `settings.toml` as UTF-8 TOML, checks names, types, and allowed values, and reports the active settings. Missing individual options take their defaults. | Compare the named setting with the options below. Use a number for `max_pages` and lowercase `true` or `false` for `outreach_draft`. File limit is 32,768 bytes. |
| 5. `font_file` | If `resume/font.ttf` exists, checks that the file can be read and is at most 12,000,000 bytes. Font format and character coverage are tested when the PDF is built. | A skip is expected with the default font. For a custom font, supply a readable static TrueType file you have permission to embed. |
| 6. `job_input` | For a job file, validates the fields, URL, and unique question IDs. For `prepare --url`, validates the supplied URL format. | Fix the named job fields or supply a public HTTPS employer link. A baseline check or `doctor --url` skips this row because neither takes a specific posting. |
| 7. `synthetic_example` | Runs a fictional application through the engine. It expects one confirmed portfolio answer, one unresolved eligibility question, one omitted skill and one omitted project, contacts skipped, and an outreach draft created. | Fix PDF dependencies first if skipped. Otherwise run `demo` to see the error and check the bundled files in `examples/`. A passing example can coexist with an incomplete personal profile. |
| 8. `candidate_pdf` | Builds your resume and extracts every page’s text. Checks that words and links fit, all required characters render, pages are nonempty, the page count fits, and the text matches the chosen resume content in order after whitespace is normalized. On success, reports the page count and which input it used. | Fix the named content or font, or choose an allowed page limit. If relevant local checks failed, fix those first. See the job-dependent cases below. |
| 9. `firecrawl_key` | For URL intake or contact search, reads the configured key and checks its local format. | Add one valid `FIRECRAWL_API_KEY` locally. With a job file and contacts off, all three Firecrawl checks are skipped. |
| 10. `firecrawl_scrape` | For URL intake, fetches `https://example.com/`. Expects HTTP 200 page metadata, nonempty HTML, a final source on `example.com`, and the text “Example Domain.” | Fix any failed local or key check first. A successful probe confirms sample-page access. `prepare --url` checks the actual employer page later. |
| 11. `firecrawl_search` | With contacts enabled, searches for `IANA example domain` with a limit of one result. Expects a list of web results with valid public source links. An empty list is a valid response. | If the search fails, check Firecrawl access, credits, and connectivity. If you don’t need leads, set `contacts = "off"` and start a fresh preparation. |

**When the job affects the PDF.** With `reorder` or `select`, a baseline PDF can exceed the limit even when a particular job’s version fits. Test that job with `doctor --job` before editing your profile. For URL intake in either mode, Doctor defers the PDF check until the posting has been fetched. The run’s `ats/pdf_verification.json` records the final check.

**When a character or link won’t fit.** The default fonts cover Windows-1252 text. A compatible custom font can add characters. The layout has fixed margins and font sizes and supports scripts that work without complex shaping, right-to-left layout, or special line breaking. A long unbroken word or URL can still exceed the line width. Correct the field named in the error and rerun the check.

### Read the result

| Output | Meaning and next step |
| --- | --- |
| `passed` | The check ran and met its acceptance rule. |
| `skipped` | Read its `detail`. A feature may be off, an input absent, a required check failed, or a job-specific PDF check deferred. |
| `failed` | Read both `detail` and `fix`. Correct the named file, field, or service, then repeat the same command. |
| `"ready": true` | No check failed for this selection. Run `prepare --job jobs/job.json` or `prepare --url "PUBLIC_HTTPS_POSTING_URL"` with the project CLI and your actual posting. |
| `"ready": false` | At least one check failed. If you ran `prepare`, look under `readiness.checks`. A failure at this point creates no application run. |

For example, a blank profile can give `profile = failed`, `synthetic_example = passed`, and `candidate_pdf = skipped` in the same report. Filling in your name, email, and a skills or experience section gives Doctor what it needs to try your PDF. [Doctor reference](docs/doctor.md)

## Optional settings

**Tailoring.** Choose how Career Ops uses your skills and projects for a particular job. Set the mode in `settings.toml`. All three modes use your own wording. [Settings example](examples/settings.toml)

| Mode | What changes for each job |
| --- | --- |
| `preserve` (default) | Includes all resume content in its original order. |
| `reorder` | Moves skills and projects with more matching job terms toward the top. |
| `select` | Also omits unmatched entries from a skills or projects list when that list has a match. A list with no matches stays complete. The handoff lists each omission. |

**Page size and drafts.** The default is A4 with a two-page limit. Choose `a4` or `letter` for `paper` and `1` or `2` for `max_pages`. Set `outreach_draft = true` to generate a message you can review and send yourself.

## Firecrawl setup

Only set up Firecrawl if you want Career Ops to fetch an employer posting or find possible contact pages. You can enable either feature independently.

1. Create a key in your Firecrawl account. [Firecrawl key dashboard](https://www.firecrawl.dev/app/api-keys)
2. Open the local `.env` file created by setup, beside `requirements.txt`. Find the existing `FIRECRAWL_API_KEY=` line and paste the key immediately after the equals sign. Save the file. Keep the value out of chat, terminal commands, and Git.
3. For **job links**, run `python -m career_ops doctor --url`. For **contact search**, set `contacts = "firecrawl"` in `settings.toml` and run `python -m career_ops doctor`. With both features selected, `doctor --url` tests both.
4. Once ready, run `python -m career_ops prepare --url "PUBLIC_HTTPS_POSTING_URL"` with the employer’s actual link, or `python -m career_ops prepare --job jobs/job.json` if you entered the job yourself.

### What gets sent and what comes back

| Feature | During Doctor | During a real application |
| --- | --- | --- |
| **Scrape** (`--url`) | Sends the known example URL to Firecrawl to test access. | Sends the employer posting URL and requests the full raw HTML. Requires an HTTP 200 page, a public final source URL, and exactly one structured `JobPosting` entry with a title, hiring organization name, and description. The final URL becomes the portal link. |
| **Search** (`contacts = "firecrawl"`) | Sends a fixed example query to test search access. | Searches for the employer’s name plus “careers recruitment contact” and requests up to five web results. Saves unique source URLs and available titles as **unverified leads**. The candidate checks who, if anyone, to contact. |

These requests use the key for authentication. The request payloads contain the URLs or search terms above. The resume, screening answers, and PDF are processed locally. Provider checks and real requests may consume credits. With both features enabled, a successful fresh URL run normally makes four requests across its two sample checks, posting fetch, and employer search.

<details>
<summary><strong>Key format, provider errors, and unsupported job pages</strong></summary>

**How the key is read.** The process environment takes priority over `.env`, even if the environment variable is empty. If a key in the file appears to be ignored, correct or unset the stale environment variable, then rerun Doctor. The file must be UTF-8, at most 32,768 bytes, with a single `FIRECRAWL_API_KEY` assignment when using this method. Matching single or double quotes around the value are accepted. The local check permits 12–200 ASCII letters, digits, hyphens, or underscores and rejects placeholder values containing `your_` in any letter case. Only a successful live probe confirms access to that feature.

| Symptom | What to check |
| --- | --- |
| Key passes, live test is skipped | Look for other failed Doctor checks. Live requests begin only when no local or credential check has failed and that feature is enabled. |
| HTTP 401 or 403 | Verify the key and its account permissions. |
| HTTP 402 or 429 | Check remaining credits, plan access, and rate limits before retrying. |
| Connection failure or interrupted response | Check network access to `api.firecrawl.dev` and retry. For other HTTP errors check provider status. |
| Unusable scrape or search response | The engine expects successful JSON data. Scrape requires raw HTML and a valid source URL. Search requires a web-results list with valid public HTTP or HTTPS links. An empty list is a successful search with zero leads. |
| Employer page is unsupported | Open the posting yourself. A listings page with several jobs, a login page, or a page without one usable structured posting can fail. If you verify a current job, copy its details into `jobs/job.json`. |
| Closing date or portal questions | A supplied `validThrough` must be an ISO date or a timestamp with a time zone. Expired or ambiguous dates stop URL intake. A URL run imports title, company, description, and the source link. Add portal questions through a job file if you want them matched to answers. |

The engine uses the Firecrawl v2 `scrape` and `search` endpoints. It requests fresh scrape content, sets a 25-second provider timeout, uses a 45-second HTTP client timeout, and caps an API response at 8,000,000 bytes. Accepted live stages save the observation used by the run so recovery can reuse it. [Provider implementation](career_ops/providers.py)

</details>

## For coding agents

Use the local Python commands from the project folder. Codex, Claude Code, and Antigravity can receive Doctor’s result automatically at session start. If the host supplies no result, run `python -m career_ops`. Use the project’s Python environment for every command. [Agent instructions](AGENTS.md)

The bundled startup hooks require Git and Python on the host’s command path. In Codex, trust the project hook in `/hooks` or Settings → Hooks to enable it. [Codex hooks](https://learn.chatgpt.com/docs/hooks) · [Claude Code hooks](https://code.claude.com/docs/en/hooks) · [Antigravity hooks](https://antigravity.google/docs/hooks)

| When | What to do |
| --- | --- |
| A new job arrives | Start a fresh `prepare --job` or `prepare --url` from the current `resume/profile.json`. Each run saves a copy of its inputs. |
| A readiness check fails | Read the exit code and JSON. Use `checks` for Doctor or `readiness.checks` for preparation. Name the failed field and fix. Ask the candidate for missing facts. |
| An existing run fails | Use `python -m career_ops status RUN_ID` with the ID from that run. Fix the recorded issue. Use `python -m career_ops prepare --resume RUN_ID` only for that same job with unchanged inputs and engine. Changed inputs require a fresh run. |
| Preparation succeeds | Report the actual stage results, PDF path, form answers, omissions, unresolved questions, and portal link. The candidate handles submission and email. |
| The candidate confirms submission | Record it locally with `python -m career_ops confirm-applied RUN_ID`. |

### Preparation stages and recovery

Doctor’s 11 checks happen before a new run begins. Once they pass, the application has a 32-character run ID. Its files live in `runs/RUN_ID/`. The following names appear in `status` and in the preparation result.

<details>
<summary><strong>The 10 preparation stages and their outputs, in order</strong></summary>

| Stage | What goes in → what comes out |
| --- | --- |
| `preflight` | Doctor’s accepted result → `preflight/readiness.json`. |
| `ingest` | Job file or fetched employer posting → checked posting in `ingest/job.json` and source details in `ingest/source.json`. |
| `taxonomy` | Posting and recorded skills → supplied keywords and literal skill mentions in `taxonomy/keywords.json`. |
| `resume` | Snapshot of your master profile, keywords, settings, and optional font → `resume/resume_content.json` and `resume/resume.pdf`. |
| `review` | Selected resume and the original facts → `review/canonical_review.json` confirming the wording, order, and omissions match the selected policy. |
| `ats` | PDF and expected text → `ats/pdf_verification.json` with the page count, extracted-text check, and terms present or absent. |
| `contacts` | Employer and enabled contact search → `contacts/contact_leads.json`. Skipped when contacts are off. |
| `package` | Job questions and confirmed profile answers → `package/form_answers.json` with matches and unresolved IDs. |
| `outreach` | Job, candidate, and enabled draft setting → `outreach/outreach_draft.txt`. Skipped by default. |
| `cockpit` | Accepted outputs → `cockpit/handoff.json` with the portal link, file paths, omissions, and open questions. |

</details>

- **Before a run exists**, correct the failed readiness checks and repeat the original command. Exit code `0` means success, `1` means a failed check or operation, and `2` means the command arguments need correction.
- **After a run starts**, `status RUN_ID` verifies its saved inputs and stage records (receipts). A stage can be `passed`, `skipped`, `failed`, `attempting` after an interruption, or `blocked` while an earlier stage is incomplete. A receipt verification error means the run failed verification.
- **To continue the same application**, fix the recorded problem and use `prepare --resume RUN_ID` with the project CLI. It continues at the first stage without an accepted receipt, with up to three attempts per stage. A corrected API key or restored connection can be used on the same run. A changed profile, job file, settings, font, engine, Python version, or PDF library requires a fresh run. If interrupted before the ID was printed, match the posting and time in `runs/RUN_ID/run.json`.

For the full stage contract and recovery rules, see the [pipeline reference](docs/pipeline.md). To check the engine locally, run `python -m unittest discover -s tests -v`.
