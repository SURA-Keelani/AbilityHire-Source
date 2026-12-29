# Product and feature guide

AbilityHire is an inclusive-employment educational prototype. The scenarios
below are intended for private demonstrations with invented accounts and job
listings. Do not import original database dumps, disclose disability details or
upload real CVs.

## Demo journeys

| Role | Demonstration |
| --- | --- |
| Guest | Switch English/Arabic; adjust accessibility settings; use public search and matching with fictional examples; explore the city/list map. |
| Seeker | Create a fictional account without disability documentation, filter jobs by skills/accommodations, save a listing, apply and check application status. |
| Employer | Create a fictional publisher account, publish a role with accommodation tags, review own applications, advance one manual status, view scoped dashboard. |
| Admin | Sign in via the separate admin entry point, inspect a fictional report, hide/restore a listing and confirm the public listing visibility changes. |

Account creation, writes and administration must use an isolated synthetic
development instance. The dedicated QA performance, accessibility and HTTPS
servers intentionally block most writes. Read [local setup](LOCAL_SETUP.md)
before running a demonstration.

## Accessibility and inclusive discovery

- The bilingual interface supports English and Arabic, including right-to-left
  layouts. Browser-local settings offer text scaling (125%, 150%, 200%),
  contrast, additional spacing, link underlines, reduced motion and reset.
  Keyboard skip links and focus handling support navigation.
- Optional voice navigation needs explicit microphone permission; it handles
  predefined navigation commands, is not a screen reader and may use the
  browser's speech service. Do not assume all browsers support it.
- Employers may report remote work, wheelchair access, screen-reader-compatible
  tools, flexible hours, sign-language support, captions/text alternatives and
  quiet workspace. Selected accommodation filters are combined with AND;
  untagged jobs are shown as not specified, not assumed inaccessible.
- The public accessibility map uses approximate supported Jordanian city
  centers for open jobs and their accommodation tags. It does not use seeker
  geolocation or private addresses. A text directory/list works without
  the external OpenStreetMap embed, which is loaded on explicit request.
  The map is not accessible-route navigation or verified workplace access.
- Automated accessibility checks target WCAG 2.2 A/AA rules, both languages,
  keyboard behavior and reflow. The remaining review items and real assistive
  technology tests prevent a conformance claim.

## AI job matching

Open the public Job Matching page. Enter up to 24 skills, optionally select
city and accommodation filters, then choose explicitly fictional demo jobs or
eligible live open jobs from the isolated database. Matching processes the
skills for the request instead of saving them to the database or training data.
The live candidate set is bounded to the newest 250 eligible listings; up to
12 nonzero matches are shown. Scores differ by method and are not directly
comparable across methods.

### Keyword method

Bilingual text normalization, a limited Arabic/English alias catalog,
TF-IDF unigrams/bigrams, cosine similarity and exact phrase matching.

`Score = round(100 × (0.65 × cosine similarity + 0.35 × explicit skill coverage))`

Coverage is the fraction of entered skills mentioned by the listing, using
phrase boundaries. This is a bounded lexical heuristic and can miss synonyms.

### Semantic method

Uses the publicly available pretrained
[paraphrase-multilingual-MiniLM-L12-v2](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2)
Sentence Transformer on local CPU (384-dimensional embeddings). It compares
skills with a job title and bounded description chunks. It averages the best
cosine similarity per skill and combines semantic similarity (70%) with
explicit coverage (30%). The 0.30 similarity eligibility threshold is an
uncalibrated demo heuristic; an exact skill match is also eligible.
An unavailable model or failed inference is visibly labeled as fallback
to keyword matching, not semantic success.

The model is prepared explicitly with internet access, then loads only from
local cache for inference. Startup warm-up moves first-use work before serving.
A bounded job-embedding cache (2,048 vectors, up to 4,096 bytes each, five-minute
access-time expiry cleanup) avoids repeat job-chunk inference. New queries use
current eligible listings; obsolete vectors may remain in memory until
expiry, eviction or process restart but are not used for missing listings.

### Experimental ChromaDB mode — local development only

Demo and live listings use separate collections synchronized from eligible
MySQL snapshots. The persistent local vector index stores job-content-derived
vectors and hashed chunk identifiers, not user skills or CVs. Each skill
retrieves at most 50 nearest chunks, includes exact matches and reranks with
the same semantic scoring. Approximate retrieval can miss results; the index
is a bounded local cache, not a full database or anonymization mechanism.
A vector failure falls back to direct semantic and then keyword matching as
applicable. The production/release dependency gate excludes ChromaDB and
orjson; do not lift that hold or install them into the clean release venv.

### CV skill suggestions — local only

The optional text PDF importer accepts a single PDF (up to 2 MiB / five pages),
rejects unreadable, encrypted or unsupported image-only documents, and
suggests allowlisted bilingual skill labels requiring seeker review. It uses
rule-based phrase extraction, not OCR or automated candidate screening.
A bounded, resource-limited subprocess receives the PDF and returns only
suggestions or safe errors. Full text, filename and query skills are not
stored in application records or sent to external inference services.
Server/proxy spooling remains a separate consideration. The resource boundary
is not a full sandbox, so the route is disabled in production mode.
See [PDF isolation](PDF_ISOLATION.md).

**Interpretation:** all ranks are text relevance for browsing jobs, not
probability of being hired, qualification, candidate quality, screening
recommendations, or proven fairness. There is no AI-based hiring decision.

## Applications and account administration

The seeker submits an application for an open, visible listing; duplicate
application/favorite behavior is covered by the database integration rehearsal.
Publishers are scoped to their own jobs and applicants and may manually move
applications through Applied, Under review, Shortlisted/Interview, Accepted
or Rejected. Accepted and Rejected are terminal; the allowed transition rules,
event history and notifications are maintained server-side. Pipeline counts
represent unique applications in their current status, not event totals.
The employer can close a listing independently of application status.

The administrator uses a distinct identity with no public sign-up or default
credentials. Reports use predefined reasons; one report per seeker/listing.
The admin can hide or restore a job independently of its employer open/closed
state, and review moderation activity. Hidden jobs are excluded from public
discovery/new applications but prior applications and employer history
persist. The dashboard does not enable automated hiring or account deletion.
See [security audit](SECURITY_AUDIT.md) for further controls and limitations.

## Explicitly deferred

Public hosting, standard-user submissions on an authenticated browser audit,
independent accessibility conformance, full PDF sandboxing, production SMTP,
target infrastructure and monitored pilot approval remain distinct tasks.
The portfolio candidate is a documented local software project, not a public
employment service.
