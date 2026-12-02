# Career Ops

Career Ops prepares a resume PDF and a set of application answers for one job. You supply your resume facts and the posting. A local Python engine builds the files, checks the PDF against your facts, and lists any questions you still need to answer. You review the results and submit the application yourself.

**For a first application, use the job-file option.** It works offline after installation, uses no API key, and lets you check exactly what the engine will read. Agents use the same commands as people.

## 1. Start the project

Open a terminal in the repository. Use Python 3.11 or later. These commands create a local Python environment, install the pinned libraries, and start the setup check.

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

In the commands below, `python` means the same interpreter you used above. Running `python -m career_ops` creates any missing local templates and runs **doctor**, the setup check. On a first run, expect `"ready": false` and a list of fields to fill. Existing inputs are preserved.

To see the engine complete a sample application before entering your details, run `python -m career_ops demo`. The demo uses a temporary folder and synthetic facts.

## 2. Fill in two files

| Local file | What to enter |
|---|---|
| `resume/profile.json` | Your name, email and at least one resume section. Add optional screening answers only when you can confirm them. See the [field guide](resume/README.md) and [filled profile example](examples/profile.json). |
| `jobs/job.json` | The title, company, public HTTPS posting link and job description. For application questions, add each exact prompt with a unique ID. See the [filled job example](examples/job.json). |

The default `settings.toml` keeps your wording and order, with a two-page limit. You can leave it as created. To change how the resume is tailored, choose one of these modes.

| Mode | Effect on your resume |
|---|---|
| `preserve` | Keeps all content in its original order. |
| `reorder` | Moves skills and projects with more literal job matches toward the top. Ties keep their original order. |
| `select` | Applies the same ordering. Within each list, if any items match, it keeps the matches and reports the omissions. A list with zero matches stays intact. |

All modes use your recorded wording. You can set `max_pages` to `1` or `2`, choose A4 or letter paper, and enable an optional outreach draft. The [settings example](examples/settings.toml) shows the exact field names.

## 3. Prepare an application

```sh
python -m career_ops prepare --job jobs/job.json
```

Preparation runs doctor on the supplied job. If a prerequisite fails, read the failed check's `detail` and `fix`, update the indicated file, and run the command again. To check the same inputs without creating a run, use `python -m career_ops doctor --job jobs/job.json`. The [doctor reference](docs/doctor.md) explains each check.

**If you have a URL instead**, put your Firecrawl key in local `.env` as the value of `FIRECRAWL_API_KEY`, or set it in your environment. Replace the quoted placeholder with the employer's actual link.

```sh
python -m career_ops prepare --url "PUBLIC_HTTPS_POSTING_URL"
```

URL intake requires one usable employer `JobPosting` entry. If the page is unsupported, use the checked job file. URL intake supplies the posting link and job details. Use the job file when you want to include portal questions. Setting `contacts = "firecrawl"` also requires the key. Doctor probes enabled provider capabilities on public examples, which may consume credits. [Get a Firecrawl key](https://www.firecrawl.dev/app/api-keys)

## 4. Review the result

A successful preparation prints `"prepared": true`, a `run_id`, the local `folder` and a `handoff`. Open these files inside that folder.

| File | What to review |
|---|---|
| `resume/resume.pdf` | Your final resume as the employer will see it. |
| `package/form_answers.json` | Answers matched to your confirmed profile by exact question text. An unknown answer is `null`. |
| `cockpit/handoff.json` | The posting link, omitted resume items, unresolved question IDs and paths to any optional drafts or unverified contact leads. |
| `ats/pdf_verification.json` | Page count, extracted-text check and literal keyword matches. |

Check the live portal for additional requirements, including questions absent from the supplied posting. Submit directly when ready. After you submit, you can record that fact locally with `python -m career_ops confirm-applied RUN_ID`. Replace `RUN_ID` with the ID printed by preparation.

## Running this with a coding agent

Codex, Claude Code and Antigravity have project-level session-start hooks. An enabled hook creates missing templates, runs doctor using the repository's `.venv` when available, and sends a short readiness result to the agent. Codex asks you to trust the hook in `/hooks` or Settings → Hooks. The launchers need Git and Python on PATH (`python` for Windows, Claude Code and Antigravity, or `python3` for Codex on macOS/Linux). A host without an active hook can run `python -m career_ops` directly. [Codex hooks](https://learn.chatgpt.com/docs/hooks) · [Claude Code hooks](https://code.claude.com/docs/en/hooks) · [Antigravity hooks](https://antigravity.google/docs/hooks)

| When the agent sees | What it should do |
|---|---|
| A failed startup or job-specific check | Read `checks` from doctor or `readiness.checks` from prepare. Name the missing file, field or credential. Ask the candidate for unknown facts and have them enter keys locally. |
| A ready baseline | Use the supplied job file or URL with `prepare`. The selected posting gets its own preflight. A synthetic demo pass establishes only that the example worked. |
| A failed stage with a run ID | Inspect `python -m career_ops status RUN_ID`. After a transient issue clears, use `python -m career_ops prepare --resume RUN_ID`. A changed profile, posting file, setting, font or engine requires a fresh preparation. |
| A completed handoff | Report the actual stage states, PDF, answers, omissions, unresolved fields and portal link. The candidate handles submission and email. Record a submission only after explicit confirmation. |

Doctor and preparation share the same readiness check. The ten preparation stages run in a fixed order. Each consumes one bundle of named inputs and publishes one receipt listing its outputs. Receipts include input and output hashes and the preceding receipt's hash. `status` verifies them before reporting the handoff.

The engine calls no LLM. Given the same local inputs and runtime, offline application artifacts are reproducible. Live posting content, search results and expiry decisions can vary with fetch time. Accepted live stages save the observation they used, and recovery reuses it. Run IDs, receipt hashes and execution timestamps identify individual runs.

Keep your profile, keys, job files, settings and runs in their Git-ignored local paths. The offline workflow keeps candidate data on the machine. Enabled Firecrawl operations send the supplied posting URL, capability probes, or a search query based on the employer name.

For exact operating instructions, stage inputs and outputs, exit codes, retry limits and older-run compatibility, see [AGENTS.md](AGENTS.md) and the [pipeline reference](docs/pipeline.md). For the original workflow and the scope of this implementation, see the [source audit](docs/source-audit.md). Run the local regression suite with `python -m unittest discover -s tests -v`.
