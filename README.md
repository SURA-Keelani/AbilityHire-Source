# AbilityHire

**An accessibility-focused employment platform with explainable, bilingual job recommendations.**

AbilityHire is an educational full-stack project exploring how job seekers with
disabilities can discover relevant opportunities without turning accessibility
needs into a candidate-ranking signal. Job seekers control their search, employers
manage vacancies and applications, and administrators moderate reported listings.

**Project status:** source-only portfolio edition, based on a locally validated
release candidate (`0.1.0-rc.1`, provisional). Not deployed publicly; not approved
for production use.

## Project origin and contributions

AbilityHire began as a collaborative academic project. This portfolio edition
includes the shared foundation and the subsequent refactoring, engineering
validation and documentation led by Sura Keelani. The original team project and
its private history are preserved separately.

## Product capabilities

| Job seeker | Employer | Administrator |
| --- | --- | --- |
| Browse, filter and save jobs | Publish and update jobs | Review listing reports |
| Skills-based job matching | Report workplace accommodations | Hide or restore listings |
| Apply and track application status | Review applicants and pipeline counts | Inspect moderation audit events |
| Profile, settings and notifications | Account-scoped dashboards | Separate admin login |

Shared capabilities include English and Arabic interfaces, right-to-left layouts,
keyboard navigation, adjustable text and contrast, and a public city-level
accessibility map with an equivalent job list. Accommodations are employer-reported,
not independently verified. Registration does not require disability documentation.

## AI and data engineering

- **Keyword matching:** bilingual normalization, TF-IDF, cosine similarity and
  explicit skill coverage; transparent 0–100 text relevance index.
- **Semantic matching:** local multilingual Sentence Transformer embeddings,
  bounded job-text chunks, explainable skill coverage, startup warm-up and
  in-process job-vector caching.
- **Vector retrieval:** optional ChromaDB experimental development path; **held
  out of the release environment** along with orjson pending security remediation.
- **CV assistance:** optional rule-based extraction of skill suggestions from
  synthetic text PDFs; isolated subprocess locally, **disabled in production
  mode** until privilege and network isolation are verified.

MySQL remains the authoritative data store. Keyword/semantic recommendations
rank jobs for seekers, not applicants for employers. Scores are not hiring
probabilities, validated qualifications or fairness measurements. This project
does not implement an LLM agent or retrieval-augmented generation.

## Architecture

```mermaid
flowchart TD
    B["Bilingual browser UI"] --> W["Flask / Jinja application"]
    W --> A["Authentication and role-scoped routes"]
    W --> M["Job matching services"]
    A --> D[("MySQL 8")]
    M --> D
    M --> K["TF-IDF and semantic embeddings"]
    M -. "development only" .-> V[("ChromaDB")]
    W --> O["Health checks and structured logs"]
    W -. "local only" .-> P["Isolated PDF worker"]
```

The local HTTPS rehearsal uses Caddy as a trusted loopback reverse proxy and
Waitress as the WSGI server. No public host or TLS certificate has been provisioned.

| Layer | Technologies |
| --- | --- |
| Web | Python, Flask, Jinja, Flask-Babel, HTML, CSS, JavaScript |
| Data | MySQL 8, relational schema, migrations and transactions |
| AI / NLP | scikit-learn, sentence-transformers, PyTorch CPU; optional ChromaDB |
| QA | unittest, Node test runner, Playwright, axe-core, real synthetic MySQL checks |
| Security & operations | Bandit, pip-audit, Waitress, Caddy, GitHub Actions, JSON logging |

See the [architecture](docs/ARCHITECTURE.md) for trust boundaries, data flow,
storage design and technical decisions.

## Verified engineering results

Selected checkpoints from local synthetic rehearsals and the successful Linux
CI run of 29 December 2026. These are not production benchmarks or certifications.

| Verification | Recorded result |
| --- | --- |
| Python suite (CI) | 233 passed, 1 intentionally skipped out of 234 |
| Node suite (CI) | 8 passed, 0 failed |
| Release dependency audit (CI) | 80 installed distributions; no known vulnerabilities reported at scan time |
| Static scan (CI) | 0 high, 26 medium, 4 low findings; 0 scan errors; review still required |
| MySQL integration and recovery | 11 integration checks passed; 17 restored tables verified |
| Local HTTPS staging | 14 passed, 0 failed |
| Public accessibility | 41 passed, 16 review, 0 failed |
| Authenticated accessibility | 123 passed, 6 review, 0 failed |
| Local performance rehearsal | 8 passed, 0 review, 0 failed after optimization |
| Local candidate preflight | 3 passed, 8 pending production gates, 0 failed |

For the scoped evidence, before/after latency and limitations, see
[QA results](docs/QA_RESULTS.md). The automated accessibility results do not
establish WCAG conformance; the dependency scan is not proof of security.

## Run locally

Use **fictional data only** in a loopback development or isolated QA setup.
The guide covers a fresh Windows environment, the existing release environment,
and safe testing without overwriting credentials or a populated database.

Start with [local setup](docs/LOCAL_SETUP.md), then use the
[product guide](docs/PRODUCT_GUIDE.md) for role-specific demo journeys.

## Repository layout

```text
website/                 Flask application, templates, static assets and services
Database/                Clean schema and four ordered migrations
tests/                   Python and JavaScript regression tests
deploy/staging/          Disposable local HTTPS reverse proxy
docs/                    Architecture, product documentation, QA and runbooks
.github/workflows/       Automated CI quality gates
main.py                  Loopback development entry point
serve.py                 Waitress release rehearsal entry point
release_readiness.py     Offline candidate preflight and input fingerprints
```

## Documentation

| Topic | Guide |
| --- | --- |
| Design, services, data and trust boundaries | [Architecture](docs/ARCHITECTURE.md) |
| Features, AI scoring and demo walkthrough | [Product guide](docs/PRODUCT_GUIDE.md) |
| Setup and safe local execution | [Local setup](docs/LOCAL_SETUP.md) |
| Verified results and remaining limitations | [QA results](docs/QA_RESULTS.md) |
| Portfolio story and evidence-backed engineering decisions | [Portfolio case study](docs/PORTFOLIO_CASE_STUDY.md) |
| Actual synthetic UI capture and video storyboard | [Demo & showcase](docs/SHOWCASE.md) |
| Security review and risk disposition | [Security audit](docs/SECURITY_AUDIT.md) |
| Database integration & recovery | [Database recovery](docs/DATABASE_RECOVERY.md) |
| Performance | [Performance QA](docs/PERFORMANCE_QA.md) |
| PDF processing boundary | [PDF isolation](docs/PDF_ISOLATION.md) |
| Accessibility | [Accessibility QA](docs/ACCESSIBILITY_QA.md) |
| Monitoring & error handling | [Observability](docs/OBSERVABILITY.md) |
| GitHub Actions | [CI quality gates](docs/CI_QUALITY_GATES.md) |
| Deployment and local HTTPS | [Deployment](docs/DEPLOYMENT.md) · [Staging QA](docs/STAGING_QA.md) |
| Candidate versioning, migration and rollback | [Production release runbook](docs/PRODUCTION_RELEASE.md) |

## Privacy, safety and current scope

This source-only edition starts from a clean Git history and excludes legacy
screenshots, database exports and personal records. The original repositories
and historical Git objects remain private. Use no real
CVs, disability documents, applicant records, database dumps, credentials or
private certificate material. The release profile excludes held dependencies and
production PDF upload. External service setup, production monitoring, real
assistive-technology evaluation, deployment approval and public launch remain
out of scope for this portfolio candidate.

Project maintainer: Sura Keelani.
