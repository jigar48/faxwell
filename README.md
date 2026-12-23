# Faxwell

[![CI](https://github.com/jigar48/faxwell/actions/workflows/ci.yml/badge.svg)](https://github.com/jigar48/faxwell/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-17324d)](LICENSE)

Built by **Jigar Prajapati** | [Portfolio](https://jigar48.github.io/automatewithjigar) | [LinkedIn](https://www.linkedin.com/in/buildaiwith-jigar-prajapati/)

**Messy fax in. Checked record out.** Faxwell turns pharmacy faxes into structured records. Claude reads the page, plain code checks what it read, and a person approves every record.

[![Claude reads a handwritten prescription and a crossed-out quantity, and marks the corrected value for a person to check](docs/demo.gif)](docs/faxwell-ai-demo.mp4)

**[Watch the full demo (84 seconds, with music)](docs/faxwell-ai-demo.mp4).** Claude is really reading the faxes. Every person and number shown is invented.

## Measured accuracy

**499 of 499 fields correct on 37 generated faxes**, with no failed documents, at an estimated $0.04 each. The set includes handwriting-style fonts, a crossed-out quantity, a phone photo, a sideways scan and a bad phone line. [Full report](reports/claude.md).

Read that number with care. The faxes are computer-generated, the set is small, and a perfect score means it is too easy to show where the reader breaks. Real faxes, and real handwriting above all, will score lower. That is why every record still goes to a person.

## Highlights

- **Every value can be traced.** Click a field and its place on the fax lights up.
- **AI doesn't get the last word.** Fixed rules catch bad NPIs, impossible dates, missing fields and duplicates, and a person approves each record.
- **Accuracy can be measured.** An evaluator scores every field on generated faxes, including handwriting, phone photos, sideways scans and bad phone lines.
- **Built for failure.** Jobs survive worker crashes, two reviewers can't overwrite each other, and the audit log is append-only.
- **Tested.** 62 API tests run against a real Postgres, and a browser script covers the main flow.

**Stack:** Python, FastAPI, Postgres, SQLAlchemy, Claude (vision and structured outputs), Next.js, React, TypeScript, Docker, GitHub Actions.

```mermaid
flowchart LR
  A[Upload or API] --> B[(Postgres queue)]
  B --> C[Worker: page images]
  C --> D[Claude reads fields]
  D --> E[Rules check them]
  E --> F[Person reviews]
  F -->|approve| G[Webhook and records API]
  F -->|reject| H[Archive]
```

**Status:** working first version, tested on generated faxes only. It has not been used with real patients or real faxes.

## How it works

1. **Intake.** A PDF, TIFF, PNG or JPEG arrives by upload or API.
2. **Reading.** A background worker turns the pages into images. Claude identifies the document type and returns each field with its confidence and its position on the page.
3. **Checking.** Fixed rules test NPI check digits, NDC format, dates, missing fields and duplicates.
4. **Review.** Selecting a field highlights it on the fax. Errors block approval, and each uncertain field has to be confirmed.
5. **Delivery.** Approved records go out through a signed webhook and an API. Every view and change is in an append-only audit log.

![Review screen: the fax on the left with the NPI highlighted, extracted fields on the right](docs/review.png)

Version 1 reads new prescriptions and refill requests. It recognizes prior authorizations, insurance cards and junk faxes, but people handle those elsewhere. Faxwell checks data entry only and makes no clinical decisions.

## Run the demo

You need Docker. The demo uses synthetic faxes and runs without an AI key.

```bash
git clone https://github.com/jigar48/faxwell.git
cd faxwell
cp .env.example .env    # then change both passwords
docker compose up -d --build
docker compose exec api python -m app.cli seed-demo
```

Open http://localhost:3000 and sign in as `admin@example.com`, `reviewer@example.com` or `viewer@example.com` with your `DEMO_PASSWORD`.

Without a key, a simple label matcher stands in for the AI. It reads two of the three sample layouts and leaves letters and scans blank.

## Turn on AI

In `.env`, set `EXTRACTOR=claude` and `ANTHROPIC_API_KEY`, then run `docker compose up -d`. Documents already in the queue keep their old results, so upload one from `samples/` to try it.

## Measure accuracy

The evaluator generates faxes with known answers and scores every field:

```bash
docker compose exec -T api python -m app.evaluate --extractor claude --set all
```

This makes 37 paid API calls: 24 standard faxes and 13 difficult ones. The difficult set covers handwriting, a crossed-out quantity, two prescribers with one ticked, two drugs on one page, a request behind a cover sheet, a sideways scan, a phone photo, a two-digit birth year, blank fields, a bad phone line and three documents that aren't prescriptions.

The figure to watch is **wrong but marked high confidence**, because reviewers aren't asked to confirm those fields one by one.

`reports/rules-baseline.md` holds the no-AI baseline. `reports/claude.md` holds the Claude result; the command in the next section rewrites it. All test faxes are generated, handwriting included, so check real, properly handled documents before relying on it.

## Make the video

One command starts a separate copy of the app, measures accuracy, records a walkthrough with the AI reading the difficult faxes, and adds the opening, closing, captions and music. You need Docker, Node 22 and `ANTHROPIC_API_KEY` in `.env`.

```bash
cd video
npm install
npm run setup
node make.mjs --ai --by "Your Name"
```

It writes `faxwell-ai-demo.mp4`, and the closing shows the measured accuracy. Add `--link yoursite.com` to show a link, or `--skip-eval` to record again without repeating the accuracy test. Without `--ai` it records the no-key demo. The app shows a small "Demo" tag while it records. The copy runs on port 3100 and is deleted afterwards; your own data isn't touched.

**Without installing anything:** add `ANTHROPIC_API_KEY` under Settings > Secrets and variables > Actions, then open Actions > AI video > Run workflow. The video and accuracy report appear at the bottom of the finished run. Untick the AI box for a free test. Change the name and link in `.github/workflows/ai-video.yml` if you fork this.

The music is original, composed by `video/music.py`.

## Connect other systems

Set `INTEGRATION_API_KEY` and send it as `Authorization: Bearer <key>`.

| Request | Purpose |
|---|---|
| `POST /api/v1/documents` | Send a document (multipart field `file`) |
| `GET /api/v1/records?after=N` | Read approved records in order. Save `next_after` and pass it next time |

Set `WEBHOOK_URL` and `WEBHOOK_SECRET` to have records pushed. To verify one, compute HMAC-SHA256 of `<x-faxwell-timestamp>.<raw body>` with the secret, compare it to `x-faxwell-signature` (`v1=<hex>`), and refuse old timestamps. A delivery can repeat, so ignore ids you have already stored.

## Design choices

| Choice | Reason |
|---|---|
| Job queue in Postgres | One less service. Jobs use `SKIP LOCKED` and leases, so a crashed worker's job is picked up again |
| Pages sent as images, not PDF | Returned positions match the page exactly |
| Rules in code, not in the prompt | They can be tested and explained, and they give the same answer every time |
| Two-digit years are refused | `03/04/26` could be a birth year of 1926 or 2026 |
| More than one drug blocks approval | Otherwise the second prescription could be lost |
| Version number on each document | Two reviewers can't overwrite each other |

## Before using real patient data

Faxwell is not HIPAA compliant by itself. At minimum:

- [ ] Sign BAAs with Anthropic and your hosting provider. Ask Anthropic whether your BAA covers the model and the beta fallback option used in `api/app/extraction.py`. The default model requires 30-day data retention.
- [ ] Use the production settings in `.env.example`, and `docker-compose.prod.yml` for HTTPS.
- [ ] Encrypt the disks and backups, and test a restore. Files are in the `files` volume; everything else is in Postgres.
- [ ] Write a retention policy. Nothing is deleted automatically, and the audit log contains patient data.
- [ ] Add single sign-on or MFA. Version 1 has passwords only, and accounts are created from the command line.
- [ ] Measure accuracy on your own documents, and get a security review.

Create the first real account (it asks for a password):

```bash
docker compose exec api python -m app.cli create-user you@example.com "Your Name" admin
```

## Development

```bash
cd api && python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt
pytest          # needs Postgres on localhost:5432 with user and password "faxwell"
```

`web/e2e.mjs` runs the main flow in a browser against a freshly seeded demo.

| Folder | Contents |
|---|---|
| `api/app` | API, worker, extraction, validation, sample generator, evaluator |
| `api/tests` | Tests, run against a real Postgres |
| `web` | Next.js app |
| `samples` | Synthetic faxes to try. `hard-*` are the difficult ones |
| `video` | Video recorder, brand cards and music |

## Contact

Built by Jigar Prajapati. For questions or work, get in touch:

- Portfolio: [jigar48.github.io/automatewithjigar](https://jigar48.github.io/automatewithjigar)
- LinkedIn: [buildaiwith-jigar-prajapati](https://www.linkedin.com/in/buildaiwith-jigar-prajapati/)

## License

[MIT](LICENSE). The fonts in `api/app/fonts` keep their own SIL Open Font License, included in that folder.
