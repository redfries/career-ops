# Pipeline reference

A single Python controller processes stages in order. Only two stages can be
skipped, based on explicit settings. A failed mandatory stage blocks everything
after it. The same controller runs the synthetic example and real preparation.

| Step | Takes | Produces | Acceptance rule |
|---|---|---|---|
| Preflight | Saved doctor result for the selected inputs and capabilities | `preflight/readiness.json` | Doctor validates the inputs, runs a complete example and checks enabled providers. URL-dependent layout is verified after ingest. |
| Ingest | Checked job JSON or a public posting URL and Firecrawl key | `ingest/job.json`, `ingest/source.json` | Validated local fields or exactly one employer JobPosting object with company, title and description. An expired structured closing date blocks URL intake. |
| Taxonomy | Accepted posting and candidate skills | `taxonomy/keywords.json` | Ordered job keywords and literal mentions of recorded skills. No eligibility or ATS scoring. |
| Resume | Profile, keywords, settings, optional font | `resume/resume_content.json`, `resume/resume.pdf` | Rendered candidate fields have JSON pointers to the profile. Fixed rules control selection, and the PDF uses fixed typography and margins. |
| Review | Canonical profile, terms, settings, rendered fields | `review/canonical_review.json` | Recompute the permitted selection and compare content, order and provenance to the draft. |
| PDF verification | Resume PDF, expected rows, terms, page setting | `ats/pdf_verification.json` | Extract every page and compare text in order. Verify the page count and report keyword matches. |
| Contacts | Accepted company name and Firecrawl key when enabled | `contacts/contact_leads.json` or skipped receipt | Validate source URLs and retain links as unverified leads. Empty results, provider failure and explicit skip have different outcomes. |
| Package | Job questions and confirmed profile answers | `package/form_answers.json` | Exact question text must match a candidate answer. Unknowns are null and listed as unresolved. |
| Outreach | Optional draft setting, role, employer, candidate name | `outreach/outreach_draft.txt` or skipped receipt | Fixed plain-text draft for candidate review. No recipient or delivery state is generated. |
| Handoff | All previous accepted stage receipts and relevant artifacts | `cockpit/handoff.json` and CLI result | Report the portal, file paths, open questions and omissions. The portal state starts as pending candidate submission. |

Each artifact path is relative to the local run folder. Only a passed preflight
creates a run, so failed prerequisites are reported under `readiness.checks`
without a run ID. For actual runs, each committed stage folder contains a
`receipt.json`. Version 2 gives each stage one named input bundle and one
accepted output receipt. The receipt records the hashes of the exact input
bytes, the preceding receipt, the run manifest and the output files, plus the
attempt and outcome. The first stage reads the saved readiness result from
the manifest. Disabled stages consume only settings and still publish a receipt.
The PDF and JSON outputs retain their individual file paths. `status`
validates the snapshot and ordered receipts before returning
the handoff. The CLI emits JSON. Exit 0 means the requested check or operation
succeeded. Preparation failures, incomplete runs and receipt errors exit 1.
Command-line usage errors exit 2.

## Settings and data boundaries

- `tailoring = "preserve"` uses recorded order. `"reorder"` ranks skills and
  projects by the count of distinct matching terms, leaving ties in source order.
  `"select"` also drops zero-match items in a list that has a positive match.
  Lists with no positive match stay intact. Experience, education, dates,
  responsibilities and other sections are preserved in all three modes.
- `max_pages = 1` or `2` sets a ceiling. `paper` is `"a4"` or `"letter"`.
  If the supplied document does not fit, the user decides what to edit.
- `contacts = "off"` or `"firecrawl"` controls a bounded search for contact
  pages. Links are leads and require human verification. A missing API key,
  invalid request or unavailable provider fails the enabled check.
- `outreach_draft = true` puts a short text draft in the bundle.
- A job file requires `title`, `company`, `url` and `description`. Optional
  `location`, `keywords` and `questions` come from the checked posting. Give
  each question a unique `id` and the exact `question` text. A URL run retains
  the employer's structured entry locally and uses its title, employer, and
  description. Portal questions can be added via the job-file path.
- Job descriptions and provider results arrive as data. They can affect literal
  matches and source-linked artifacts. Candidate facts and stage permissions
  come from local inputs and code. The engine calls no language model.

## Reproducibility

With the same source inputs, settings, font, Python and pinned PDF libraries,
local preparation uses fixed ordering and normalizes PDF metadata. The CLI
sets a fixed PDF creation epoch and clears ReportLab environment overrides for
its own process. A regression test varies the epoch, a ReportLab setting and Python hash seeds
and compares every local stage artifact byte for byte. Review recomputes
candidate content from the source. It does not use a language model or judge
the truth of the candidate's facts.

Firecrawl's content, availability and search results can change between requests.
For an enabled live stage, the controller captures the structured posting and
observation time or the contact query and returned URL/title pairs. It passes
those bytes to the worker, publishes them in the stage's `observation.json`
and records their hash as an input. Given these saved inputs, both workers
can reproduce their outputs offline. URL intake evaluates any structured closing
date at the saved observation time. Contact
leads are sorted by URL, with a fixed tie-break for duplicate titles from the
returned result set. Once these stages pass, resume uses the accepted artifacts
and their hashes. It does not fetch an already accepted source again.

Run IDs, timestamps, attempt counts and receipt hashes record individual
executions and can differ. They do not change resume wording, selection, or
form answers. See [the doctor reference](doctor.md) for every preflight check.

## Recovery

A run snapshots its inputs and the passed doctor report together, so resume
can recover even before the first receipt is published. Each accepted stage is published by a single
directory rename under the run's local lock. An interruption can leave an
`attempting` stage without an accepted receipt. Resume checks the snapshots,
live source files, engine version and artifact hashes, then continues at the
first unaccepted stage. A stage gets at most three attempts per run. A changed
job file, profile, settings file, font, code, or PDF runtime requires a new run.
A corrected key or recovered provider can be used with the same run.
If an interruption occurred before the CLI printed its run ID, look in
`runs/` for the 32-character folder whose `run.json` matches the posting and
creation time. Use the folder name with `status` and `prepare --resume`.
Version 1 runs remain readable with `status` under their original receipt
rules. Start a fresh run to prepare with the updated engine.

Run records are for a trusted local workspace. Keep the workspace on a
filesystem with local locking and atomic rename semantics, and use one device
at a time. A process that can edit both the code and the private run records has
the same access as the workspace owner. The verification describes source
lineage and observed PDF text. The candidate checks factual accuracy, employer
requirements and submission status.
