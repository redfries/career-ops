# Put your resume data here

Run `python -m career_ops init` to create `resume/profile.json`. Keep your
confirmed facts in that local, ignored file. If you have a PDF, DOCX or LaTeX
resume, transfer the facts into the JSON fields and review them before use.
The engine reads the structured file. See [a filled example](../examples/profile.json).

| Field | What to enter |
|---|---|
| `candidate.name`, `candidate.email` | Required name and email as they should appear on the PDF |
| `candidate.phone`, `candidate.headline`, `candidate.links` | Optional phone, headline and array of public HTTPS links |
| `summary`, `skills` | Optional summary and array of skill names you can support |
| `experience` | Array of entries with `title`, `organization`, `kind`, `dates`, and optional `bullets`. Use the actual role category, such as Internship or Volunteer. |
| `education` | Array with `degree`, `institution`, `dates`, optional `status`, and optional `bullets` |
| `projects` | Array with `name`, `kind`, optional `url`, and optional `bullets` |
| `additional_sections` | Array with `heading` and an array of `lines` for certifications, activities or other confirmed content |
| `answers` | Optional array with exact `question` text and your verified `answer`. Use an answer only when it is accurate wherever that exact text occurs. |
| `memory` | Saved background notes and choices for skills and projects across applications. |

## Save your preferences

Add this optional object to `resume/profile.json`. Use your own exact skill
and project names from the same file.

```json
{
  "memory": {
    "notes": ["Prefer data tooling roles. Check with me before using old project metrics."],
    "keep_skills": ["SQL"],
    "omit_skills": ["CSS"],
    "keep_projects": ["Dataset Audit"],
    "omit_projects": ["Layout Library"]
  }
}
```

Notes are for you and your agent to consult. Add facts you want printed to
the relevant resume section. A keep choice retains that item in `select`
mode even when the current job has no matching term. An omit choice leaves
the item off in every mode and appears in the omissions report. Doctor
flags unknown names, names that match several entries, and opposing choices.

Provide at least one resume content section. Omit unknown optional text fields
and use empty arrays for sections you have yet to fill. Dates and employment
scope are printed as provided. Keep private screening facts in `answers` only
if you want them stored locally. Screening answers do not appear on the PDF.

The default fonts cover Windows-1252 text. For other characters, place a
static TrueType font you are permitted to embed at `resume/font.ttf`. The
doctor checks glyph coverage and extracted text. Scripts that need shaping,
right-to-left layout, or script-specific line breaking are outside this
layout's support. The engine uses fixed margins and font sizes, and checks
the chosen page limit without auto-shrinking content.

Run `python -m career_ops doctor` after edits. It reports any missing or
invalid field paths and generates a temporary baseline PDF from your profile.
