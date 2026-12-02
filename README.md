# Career Ops

Prepare a resume and application package for one job at a time. A local Python
engine checks your setup, renders a resume from confirmed facts, verifies the PDF
text, and records what each stage did. Use it from a terminal, Codex, Claude Code,
Antigravity, or another agent with local shell access.

## Start here

In an agent, start with: “Read AGENTS.md, run the readiness check, and guide me
through the fields or credentials I still need to supply.”

Open this repository in your terminal or agent. Use Python 3.11 or later.
Install the dependencies in a virtual environment if your Python installation
requires one. Use the same interpreter for the remaining commands
(`py -3` on Windows or `python3` on macOS/Linux if `python` is unavailable).

```sh
python -m pip install -r requirements.txt
python -m career_ops init
python -m career_ops doctor
```

1. Fill in **`resume/profile.json`** using your verified resume facts. The
   [resume guide](resume/README.md) maps each field to what you need to supply.
2. Review **`settings.toml`**. `preserve` keeps all content and order.
   `reorder` sorts skills and projects by literal job matches. `select` also
   omits unmatched items in those lists when the list has at least one match.
   All three modes keep exact candidate wording. The maximum PDF length is one
   or two pages, with two as the default.
3. Choose your input. Copy a posting into **`jobs/job.json`** using the filled
   [job example](examples/job.json), or give the engine a public posting URL.
4. Run the matching command. Preparation runs preflight automatically.

| Use case | Command |
|---|---|
| Check a specific job file | `python -m career_ops doctor --job jobs/job.json` |
| Check readiness for URL intake | `python -m career_ops doctor --url` |
| Prepare a checked job file | `python -m career_ops prepare --job jobs/job.json` |
| Prepare a posting URL | `python -m career_ops prepare --url "https://employer.example.com/job/123"` |
| Try the engine with synthetic data | `python -m career_ops demo` |
| Verify an existing bundle | `python -m career_ops status RUN_ID` |
| Resume after an execution failure | `python -m career_ops prepare --resume RUN_ID` |

The doctor runs a complete synthetic application in a temporary folder, checks
your own inputs, and renders and extracts a temporary PDF. It prompts for
missing material by file and field. When starting with a job URL, preflight
checks your baseline resume and URL-fetch capability. The job-specific PDF
is verified during preparation. A manual job file enables the exact same
job-specific selection during preflight.

## API keys

| Operation | Credential | Where to put it |
|---|---|---|
| Job file, resume, review, form package, outreach draft, handoff, synthetic demo | None | Use local inputs |
| Fetch a supplied URL or enable contact leads with `contacts = "firecrawl"` | `FIRECRAWL_API_KEY` | Create a [Firecrawl API key](https://www.firecrawl.dev/app/api-keys). Add it to local `.env` or your process environment. |

Enabled Firecrawl operations are tested on a fixed public example. Those calls
may use provider credits. The real URL path reads a single employer-provided
`JobPosting` entry from HTML. If the page requires login or does not expose one
usable entry, use a job file you have checked. Contact research returns source
links as leads for human review. Apify, Notion, Resend, agent API keys and a
LaTeX installation are unnecessary for this release.

## Review the result

Each successful command prints a run ID, a local folder and paths to the PDF,
PDF verification, source-backed form answers, and optional artifacts. The
handoff also lists resume omissions and unanswered questions. Review the
employer's application page and submit directly. If you want to record a
completed submission, run `python -m career_ops confirm-applied RUN_ID` after
submitting.

Keep your personal profile, settings, job inputs and outputs in the ignored
paths created by `init`. These files and the run snapshots contain your data.
The local flow keeps the resume and screening answers on your machine. When
Firecrawl is enabled, it receives the supplied URL, the fixed example requests
and, for contacts, a search query built from the employer name.

## Agent and developer reference

- [AGENTS.md](AGENTS.md) gives any assistant the setup and operating instructions.
- [Doctor check reference](docs/doctor.md) maps each diagnostic to the exact
  input, credential, or command needed to fix it.
- [Pipeline stage reference](docs/pipeline.md) describes stage inputs, outputs,
  decisions and recovery.
- [Source audit](docs/source-audit.md) describes the original implementation and
  what changed in this public release.
- Run `python -m unittest discover -s tests -v` for isolated regression checks.

The command line is the common integration across agents. Claude Code loads a
small `CLAUDE.md` import, and Antigravity supports a root `AGENTS.md`.
Hosts with restricted terminal or network access may require permission for the
relevant command. The repository needs no hosted workflow service.
[Claude Code project memory](https://code.claude.com/docs/en/memory) ·
[Antigravity workspace rules](https://antigravity.google/docs/rules/)
