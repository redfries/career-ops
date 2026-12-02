# Career Ops

**Find jobs, prepare a resume for each one, and review everything before you apply.**

Career Ops finds openings with Apify or starts with a job you give it. For each job, it creates a PDF resume, shows which job terms appear in it, and drafts answers to application questions. It can also look for hiring contacts and send an email through Resend after you approve the exact message.

[Get started](#get-started) · [See the stages](#how-the-pipeline-works) · [Find jobs with Apify](#find-jobs-with-apify) · [Send an outreach email](#send-an-outreach-email)

## What you get

| Output | What you can do with it |
| --- | --- |
| **Resume PDF** | Open the resume and check the wording and layout before uploading it. |
| **ATS check** | See whether the PDF text can be read in order, how many pages it has, and which job terms appear. |
| **Application answers** | Review answers drawn from your saved answers and fill in any gaps. |
| **Job and application record** | Find the employer’s link, your files, and the current state of the job in one place. |
| **Optional outreach** | Review contact sources and an email preview. Approve it to send through Resend. |

## Get started

1. **Install Python 3.11 or newer and set up the project.** Run these commands in the project folder.

   <details>
   <summary>Windows PowerShell</summary>

   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe -m career_ops
   ```

   </details>

   <details>
   <summary>macOS or Linux</summary>

   ```sh
   python3 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   .venv/bin/python -m career_ops
   ```

   </details>

   Below, `python` means the Python inside `.venv`. The first run creates your starter files. Doctor will ask for your profile details when the template is blank.

2. **Fill in `resume/profile.json`.** Enter your name, email, and at least one resume section. Save reusable application answers and any preferences for skills or projects. Keep background notes in `memory.notes` for future sessions. [Example profile](examples/profile.json) · [Resume and preferences guide](resume/README.md)

3. **Give it one job.** Copy a posting into `jobs/job.json` or supply an employer link. The job-file path works offline with the default settings. A link needs a Firecrawl key.

   ```sh
   python -m career_ops doctor --job jobs/job.json
   python -m career_ops prepare --job jobs/job.json
   ```

   For a link, use `python -m career_ops prepare --url "POSTING_URL"`. To try the pipeline with sample data first, run `python -m career_ops demo`. [Example job file](examples/job.json)

4. **Open the folder from the result.** Review `resume/resume.pdf`, `ats/pdf_verification.json`, and `package/form_answers.json`. The summary in `cockpit/handoff.json` links to the employer portal and shows any unanswered questions or omitted resume items. Check the portal for additional questions before you submit. After submitting, you can record it with `python -m career_ops confirm-applied RUN_ID`.

## How the pipeline works

| Stage | What happens |
| --- | --- |
| **Job discovery** · optional | <img src="docs/icons/apify.png" height="18" alt=""> Apify finds openings. SQLite keeps each posting and its history so repeated scrapes reuse the same record. You can also give Career Ops a job directly. |
| **1. Doctor** | Checks your profile, saved preferences, PDF setup, selected job input, and the keys you need. Preparation stops here if a required check fails. |
| **2. Read the posting** | Loads job details from your file, the queue, or a public employer page fetched with <img src="docs/icons/firecrawl.png" height="18" alt=""> Firecrawl. |
| **3. Find job terms** | Reads the job’s supplied keywords and checks for literal mentions of skills saved in your profile. |
| **4. Build the resume** | Uses your saved wording in a single-column PDF. Your settings control whether skills and projects can be reordered or omitted. |
| **5. Review resume content** | Checks that the text and order match the saved profile and your choices. |
| **6. Check the PDF** | Extracts text from every page, compares it with the resume, checks the page limit, and lists job terms found or missing. The report measures PDF readability and keyword matches. |
| **7. Find hiring contacts** · optional | Firecrawl searches public recruiting pages. Each lead includes its source link for you to check. |
| **8. Draft form answers** | Uses your saved answer when the question is an exact match. Puts the remaining questions on your review list. |
| **9. Draft outreach** · optional | Writes a short email about the role. You can supply your own wording when you review the recipient. |
| **10. Review your application** | Collects the portal link, PDF, answers, and open items. You submit through the employer’s portal. |
| **Approve and send** · optional | Shows the verified contact source, sender, recipient, subject, and message. <img src="docs/icons/resend.jpg" height="18" alt=""> Resend sends the email once you approve that preview. |

Every run starts from the current `resume/profile.json` and stores its own copy. The default `preserve` mode keeps the source order. `reorder` ranks skills and projects by job terms. `select` can also leave out unmatched items. Your saved keep and omit choices apply across jobs. [Stage details and recovery](docs/pipeline.md) · [Doctor checks and fixes](docs/doctor.md)

## Find jobs with Apify

Put `APIFY_API_TOKEN` in your local `.env`. Use an Actor you have access to, or import an existing dataset. Save your Actor input under `jobs/`. Actor runs may use your Apify credits. [Apify API setup](https://docs.apify.com/integrations/api)

```sh
python -m career_ops doctor --apify
python -m career_ops discover --actor owner/actor --input jobs/apify-input.json
python -m career_ops queue list --state queued
python -m career_ops prepare --next
```

- Use `discover --dataset DATASET_ID` for a completed run. This also works when a synchronous Actor request times out or its output is too large. [Apify Actor API](https://docs.apify.com/api/v2/actor-run-sync-get-dataset-items-post)
- Use `queue add --job jobs/job.json` or `queue add --url "POSTING_URL"` to save a job for later. Direct `prepare --job` and `prepare --url` also record it in the queue.
- Use `doctor --queued JOB_ID` to check a specific queued job and `prepare --queued JOB_ID` to choose it. Complete postings can be prepared offline with contacts off. Link-only postings use Firecrawl.

The queue uses LinkedIn and Indeed posting IDs when it recognizes them. Other links are matched after removing common tracking parameters. Separate sites may still list the same vacancy under unrelated links. If an Actor uses different field names, pass a map such as `--url-field job.postingUrl` or `--description-field job.descriptionText`. See `discover --help` for the full list.

## Send an outreach email

1. In `settings.toml`, set `outreach_send = true` before preparing a run. This enables Firecrawl contact research and the outreach draft.
2. Put `FIRECRAWL_API_KEY`, `RESEND_API_KEY`, and `RESEND_FROM_EMAIL` in your local `.env`. Use a sending key and a sender on your verified Resend domain. Replies go to your profile email. Run `python -m career_ops doctor --resend` to check local setup and Firecrawl search and scraping. [Resend API keys](https://resend.com/docs/dashboard/api-keys/introduction) · [Resend domains](https://resend.com/docs/dashboard/domains/introduction)
3. Review `contacts/contact_leads.json` after preparation. Check that the person works with the employer and is the right contact for the role. In `jobs/contact.json`, save their `name`, public work `email`, and HTTPS `source_url`. Add `subject` or `message` if you want to use your own wording. The preview checks that the public page shows both the name and exact email.
4. Review the source and the full email preview, then approve its hash to send.

   ```sh
   python -m career_ops preview-outreach RUN_ID --contact jobs/contact.json
   python -m career_ops send-outreach RUN_ID --approve APPROVAL_SHA256
   ```

   `status RUN_ID` shows the Resend message ID once accepted. If the request is interrupted, retry the same approval within 24 hours. After that, check Resend before taking further action. [Resend retry behavior](https://resend.com/docs/dashboard/emails/idempotency-keys)

Example `jobs/contact.json`

```json
{
  "name": "Taylor Example",
  "email": "taylor@example.com",
  "source_url": "https://example.com/careers/team"
}
```

## Doctor and recovery

Run `python -m career_ops` to create any missing templates and check your setup. Use `doctor --url` for the Firecrawl link-fetch check, `doctor --apify` for the Apify account check, and `doctor --resend` for outreach setup. You can combine the provider flags. Doctor reports each failed check and what to fix. [Doctor reference](docs/doctor.md)

If preparation stops after creating a run, use `status RUN_ID` to find the failed stage. Run `prepare --resume RUN_ID` after fixing a provider outage or key. Start a fresh run if the resume, job, settings, font, or engine changes. [Recovery instructions](docs/pipeline.md#recovery)

Keep your profile, job files, queue, keys, and results in the local ignored paths. If you are using a coding agent, open this repository and ask it to follow the [agent guide](AGENTS.md).
