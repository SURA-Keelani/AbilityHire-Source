# AbilityHire — engineering case study

**Accessibility-focused employment discovery with explainable job matching**

Original collaborative academic project · Portfolio refactor and engineering
validation led by Sura Keelani · Full-stack application and applied NLP ·
Locally evaluated prototype, not publicly deployed · Provisional candidate 0.1.0-rc.1

## The problem

A job seeker should be able to discover relevant employment opportunities
using professional skills and voluntarily selected workplace preferences.
Information about accommodations can be difficult to find, and a relevance
score should not be misrepresented as an automated decision about a person.

AbilityHire explores this problem through a bilingual employment platform with
separate seeker, employer and administrator workflows. It presents job-relevance
evidence to the browsing seeker; hiring decisions remain manual.

## Project objective and constraints

Build an accessible and explainable end-to-end prototype, then improve its
maintainability, repeatability, security posture and release readiness.

- Support English and Arabic navigation, accessible interface controls and
  employer-reported workplace accommodation filters.
- Rank jobs by skills without using disability information, protected attributes
  or identity as ranking inputs.
- Keep relational records authoritative and AI inference local.
- Use fictional records for testing; keep legacy repository history private.
- Treat release and production approval as separate from development exploration.

The work focuses on an educational portfolio candidate. There are no claimed
active users, business outcomes, production deployments or validated hiring
success metrics.

## Solution and architecture

A modular Flask application serves a bilingual Jinja/JavaScript UI, with
MySQL as its source of truth. The seeker can search, match, save and apply;
the employer publishes jobs and tracks application statuses; the administrator
reviews reports and manages reversible moderation.

```mermaid
flowchart LR
    U["Seeker: skills + optional preferences"] --> F["Eligible job filtering"]
    D[("MySQL open jobs")] --> F
    F --> M["Explainable ranking"]
    M --> T["TF-IDF / local multilingual embeddings"]
    T --> R["Ranked roles + matched skills"]
    P["Employer: jobs and manual application statuses"] --> D
    A["Admin: report review and listing moderation"] --> D
```

The local HTTPS rehearsal additionally exercises Caddy, Waitress, secure
origin checks, health endpoints and structured request events. Optional
development-only ChromaDB derives its vector cache from job listings.
[Architecture details](ARCHITECTURE.md) · [Product guide](PRODUCT_GUIDE.md)

## Engineering challenges and decisions

### 1. Make AI matching explainable and seeker-controlled

**Challenge:** keyword overlap alone misses synonyms, while a single opaque
score can be misinterpreted as a person's qualification or hiring probability.

**Implementation:** two bounded scoring modes using TF-IDF/cosine similarity
with explicit skill coverage (keyword), and a pretrained multilingual
Sentence Transformer with skill-to-job-chunk similarity (semantic).
The UI labels each method and its fallback behavior. City and employer-reported
accommodations filter eligible jobs before ranking; users can review which
skills were explicitly mentioned.

**Result:** demonstrated local keyword and semantic matching with fictional
examples and no remote inference requests during matching. A 0–100 relevance
index is advisory, not a fairness or hiring-outcome measure. The optional
vector retrieval path remains a development experiment.

### 2. Reduce repeated semantic inference cost

**Challenge:** in the initial small QA workload, the first semantic HTTP
request took 31,248 ms and repeated job-chunk inference added noticeable latency.

**Decision:** warm the cached local model before binding the release server;
cache bounded, content-hashed job embeddings and always filter from the
current eligible listing query. Keep user skills, CVs and identity out of
the shared cache.

| Warm semantic stage (local QA) | Before p95 | After p95 |
| --- | ---: | ---: |
| One concurrent client | 340 ms | 53 ms |
| Two concurrent clients | 717 ms | 120 ms |

**Result:** approximately 6.4× and 6.0× lower observed p95 respectively in the
two tiny synthetic runs. The first HTTP request after the warm-up attempt
was 689 ms; starting the model earlier shifts startup cost, not eliminates it.
Some GET/keyword stages varied or regressed slightly. No public capacity or SLA
is inferred. See [QA results](QA_RESULTS.md).

### 3. Improve reliability, security and release discipline

**Challenge:** separating account roles, preserving application ownership and
safely operating optional dependencies and document-processing capabilities.

**Decisions and results:**

- Isolated MySQL QA schemas verified transactions, rollback, foreign keys,
  duplicate constraints, role boundaries and an actual synthetic backup/restore;
  17 restored table definitions and content fingerprints matched.
- Added form CSRF/origin checks, revocable sessions, nonce CSP, bounded rate
  limiting, generic error responses and structured events with request IDs.
  Local Caddy HTTPS rehearsal passed 14 checks.
- Isolated PDF extraction with resource and process limits, then explicitly
  held production upload until a true privilege/network sandbox is validated.
- Excluded security-held ChromaDB/orjson from the release environment rather
  than ignoring advisories. CI installed CPU PyTorch, audited the complete
  resolved release inventory and enforced an updated setuptools floor after
  the scanner detected a vulnerable version.
- GitHub Actions requires the release build/test and static scan jobs to
  succeed before its aggregate quality gate. Manual PR review is the
  project rule because the private repository plan does not enforce it.

## Verification snapshot

| Quality dimension | Recorded outcome | Scope |
| --- | --- | --- |
| Regression tests | 233 Python passed + 1 planned optional skip; 8 Node passed | Linux CI on merged candidate, 29 Dec 2026 |
| Relational integrity and restore | 11 integration checks passed, 17 restored tables matched | Local synthetic MySQL instance |
| HTTPS rehearsal | 14 passed, 0 failed on rerun | Local trusted proxy/internal CA |
| Public accessibility | 41 PASS, 16 REVIEW, 0 FAIL | Automated bilingual browser audit |
| Authenticated accessibility | 123 PASS, 6 REVIEW, 0 FAIL | Read-only synthetic role sessions; not conformance |
| Dependency/security scan | 80 distributions audited, no known vulnerabilities reported; Bandit 0 HIGH / 26 MEDIUM / 4 LOW | Point-in-time scan; retained review findings |
| Candidate preflight | 3 PASS, 8 PENDING, 0 FAIL | Local candidate checks, not deployment approval |

These are evidence-backed test counts from separate checkpoints, not a
single summed pass rate. Full production deployment, representative load,
independent security evaluation, screen-reader and accessibility certification,
real-world ranking validation and public release are deferred.
[Full QA evidence and limitations](QA_RESULTS.md)

## Skills demonstrated

| Area | Evidence |
| --- | --- |
| Full-stack engineering | Flask, Jinja, responsive bilingual UI, authentication and dashboards |
| Applied AI/NLP | TF-IDF, similarity, multilingual embeddings, hybrid relevance and fallback |
| Data engineering fundamentals | MySQL schema, versioned migrations, transactions, integrity checks, backup/restore |
| Software quality | Unit tests, fixture isolation, browser audits, benchmarks and failure handling |
| Secure development | Threat-aware boundaries, role ownership, dependency holds, restricted upload, privacy-safe logging |
| DevOps and release fundamentals | Git feature branches, PR review, GitHub Actions, CPU dependency optimization, HTTPS rehearsal, release preflight |

## Portfolio-ready summary

> AbilityHire is an accessibility-focused employment prototype built with
> Flask, MySQL and local multilingual NLP. It combines seeker-controlled,
> explainable job recommendations with bilingual accessibility features,
> relational application workflows and role-based moderation. The project
> emphasizes reproducible testing, measured semantic inference optimization
> and security-conscious release preparation rather than automated hiring.

**Suggested CV bullets (choose according to space and relevant role):**

- Developed a bilingual Flask/MySQL employment prototype with explainable
  TF-IDF and multilingual embedding-based job ranking, plus role-scoped
  workflows and accessibility preferences.
- Optimized local semantic matching with startup warm-up and bounded
  job-embedding caching, reducing observed single-client warm p95 from
  340 ms to 53 ms in a small synthetic benchmark.
- Established reproducible CI quality gates and local MySQL backup/restore,
  accessibility, logging and HTTPS staging rehearsals; 233 Python and
  eight Node tests passed on the documented candidate CI run.

The summary and CV bullets describe the portfolio refactor and may be used
independently of the source snapshot. Don't claim production deployment, paid client work, RAG, autonomous
agents, certifications or results from real users.

## Suggested visual evidence for a future demo or portfolio page

Capture from the user's own local instance with fictional data, after selecting
English/Arabic and closing private terminals or editor tabs. Do not include
password prompts, tokens, local account paths, emails, real CVs, dumps or
private repository history. No screenshots or live-host links are fabricated.

1. Public landing page or accessibility settings (bilingual UI).
2. Fictional job matching results with the labeled method and matched skills.
3. Employer dashboard with synthetic pipeline counts.
4. User-controlled application tracking or moderation on fictional records.
5. Architecture diagram and simple before/after performance comparison.

Keep the original repository history and raw CI artifacts private. This
source-only edition omits personal records and legacy screenshots; public
showcase materials should use approved synthetic screenshots.

## What comes next

Prioritize portfolio demonstration and documentation over launching a real
employment service. A public pilot would need separate host and secret
provisioning, actual migration/rollback verification, security and accessibility
review, representative load, privacy/retention review and explicit approval.
