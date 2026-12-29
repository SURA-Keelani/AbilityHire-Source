# System architecture

AbilityHire is a modular Flask monolith, designed for a single-process local
rehearsal. The architecture retains relational consistency in MySQL and isolates
optional job-search capabilities from the account and application workflow.
A distributed, multi-tenant or publicly deployed service has not been validated.

## Runtime topology

```mermaid
flowchart LR
    U["Browser: EN / AR"] -->|"Local HTTP or QA HTTPS"| E["Caddy: HTTPS rehearsal"]
    E -->|"Loopback and trusted forwarding"| S["Waitress / Flask"]
    U -. "development HTTP" .-> S
    S --> A["Auth, views and admin blueprints"]
    A --> D[("MySQL: authoritative records")]
    A --> M["Matching services"]
    M --> D
    M --> L["TF-IDF / cached local model"]
    M -. "development only" .-> C[("Local Chroma index")]
    A -. "local only" .-> P["Bounded child PDF parser"]
    S --> O["JSON events, request IDs and health"]
    U -. "explicit opt-in" .-> X["OpenStreetMap embed / browser voice services"]
```

The Caddy/Waitress relationship represents the local HTTPS rehearsal, not a
public deployment. The backend binds to loopback; production-mode requests
must arrive over a trusted proxy with the canonical secure origin. The
development entry point refuses production mode.

## Components and boundaries

| Component | Responsibility | Primary source |
| --- | --- | --- |
| Application factory | Environment-based settings, extensions, blueprints, security and health | [website/__init__.py](../website/__init__.py) |
| Authentication | Registration, role sessions, login and reset | [website/auth.py](../website/auth.py) |
| Product routes | Jobs, profiles, saved roles, notifications and applications | [website/views.py](../website/views.py) |
| Administrator | Separate admin identity, reports and reversible moderation | [website/admin.py](../website/admin.py) |
| Application workflow | Status transition rules and ownership-scoped tracking | [website/application_tracking.py](../website/application_tracking.py) |
| Employer analytics | Scoped aggregates and application pipeline | [website/employer_dashboard.py](../website/employer_dashboard.py) |
| Accessibility | Workplace tags, map/list filtering and bilingual interface | [website/accommodations.py](../website/accommodations.py), [website/accessibility_map.py](../website/accessibility_map.py) |
| Ranking | Keyword, semantic and optional vector modes | [website/job_matching.py](../website/job_matching.py), [website/semantic_matching.py](../website/semantic_matching.py), [website/vector_matching.py](../website/vector_matching.py) |
| CV isolation | Validation, resource-limited child process, narrow response | [website/cv_isolation.py](../website/cv_isolation.py), [website/cv_worker.py](../website/cv_worker.py) |
| Cross-cutting security | Form token/origin validation, sessions, rate limits, nonce CSP | [website/security.py](../website/security.py) |
| Operational controls | Structured event contract and health endpoints | [observability_core.py](../observability_core.py), [website/observability.py](../website/observability.py), [website/health.py](../website/health.py) |
| Deployment | Release dependency hold, canonical HTTPS and loopback WSGI runner | [deployment_config.py](../deployment_config.py), [serve.py](../serve.py) |

## Relational data model

The clean schema is reconstructed from the application, with 17 tables in
the tested database. The following is a selected relationship diagram, not
a complete ERD; see [schema.sql](../Database/schema.sql) for exact columns,
keys and referential actions.

```mermaid
erDiagram
    JOBPUBLISHER ||--o{ JOB : publishes
    JOB ||--o{ APPLYTO : receives
    JOBSEEKER ||--o{ APPLYTO : submits
    JOB ||--o{ JOB_ACCOMMODATIONS : reports
    JOB ||--o{ APPLICATION_STATUS_EVENTS : records
    JOBSEEKER ||--o{ APPLICATION_STATUS_EVENTS : receives
    JOB ||--o{ JOB_REPORTS : flagged
    JOBSEEKER ||--o{ JOB_REPORTS : reports
    JOB ||--o| JOB_MODERATION : moderated
    ADMIN_USERS ||--o{ ADMIN_AUDIT_EVENTS : records
```

Other tables cover favorites, notifications, settings, legacy accessibility
location storage, password resets, pending registrations and account sessions.
Foreign keys, unique constraints and transactions help preserve consistency.
Application authorization still enforces ownership; a relational constraint
alone cannot prove role eligibility. Admin moderation is independent of an
employer's open/closed status. Hiding a job excludes it from public discovery
without deleting application history.

The ordered migration files add accommodations (001), application tracking
(002), administrator features (003) and security/session support (004).
The fresh schema already includes their structures. Existing real data must
never be overwritten with the fresh schema or migrated blindly.

## Matching data flow

```mermaid
flowchart TD
    A["Seeker-entered skills and optional filters"] --> B["Validate, bound and normalize input"]
    B --> C{"Source"}
    C -->|"Open jobs"| D["Fresh public/eligible MySQL query"]
    C -->|"Demo"| E["Fictional in-memory examples"]
    D --> F["Title and description"]
    E --> F
    B --> G["Query tokens / ephemeral embeddings"]
    F --> H{"Matching method"}
    G --> H
    H --> I["TF-IDF + exact skill coverage"]
    H --> J["Semantic cosine + exact skill coverage"]
    H -. "development only" .-> K["Chroma retrieval + semantic rerank"]
    K -. "on failure" .-> J
    J -. "on failure" .-> I
    I --> R["Ranked jobs with score, labels and matching skills"]
    J --> R
    K --> R
```

Matching selects eligible jobs, never applicants. Closed or hidden jobs are
excluded; location and all selected accommodation tags filter live results.
The keyword method is deterministic for a fixed bounded input; semantic
inference uses cached local CPU model files with explicit fallback labels.
The semantic cache stores bounded, content-hashed job-chunk vectors only;
queries and CVs are not written into that cache. Development-only persistent
vector data derives from job content and is not anonymized. No LLM, RAG or
autonomous agents are part of the implementation.

## Security and privacy boundaries

- Role-based application authorization and employer ownership are separate
  from administration and public searching. Password hashes and expiring
  revocable session digests are stored server-side; form submissions require
  same-origin checks and a CSRF token.
- A nonce-based CSP, restricted browser features and response headers reduce
  browser-side exposure. The local rate limiter is per process; no public
  edge rate-limit or distributed abuse protection is asserted.
- The production configuration forces a release profile, canonical HTTPS and
  secure cookies. ChromaDB and orjson are excluded while held. The PDF route
  is unavailable in production mode; local subprocess limits do not constitute
  an OS privilege or network sandbox.
- Structured events correlate fixed route names, timing and status without
  storing request data or exception text. Proxy and third-party log streams
  require their own policies. Public map content loads only on opt-in; voice
  recognition may be handled by the browser's external service.

## Main design decisions and trade-offs

| Decision | Rationale / limitation |
| --- | --- |
| Modular monolith | Easier to operate and test at project scale; no distributed guarantees. |
| Relational source of truth | Transactions and constraints for application flows; vector cache is derived, not authoritative. |
| Explainable hybrid ranking | Text relevance and skill evidence are understandable; heuristic scores are not hiring predictions. |
| Local CPU inference | No remote inference request; startup cost, memory and throughput remain target-specific. |
| Optional features with explicit holds | Preserve local exploration without shipping known-held packages or unsafe public PDF uploads. |
| Loopback-only QA and synthetic fixtures | Reproducible tests without touching real accounts; not a representative public workload. |
| Automated gates plus manual approval | Fail on blocked checks; repository plan does not enforce branch protection, so owner review is required. |

See [QA results](QA_RESULTS.md) for demonstrated outcomes and
[production release](PRODUCTION_RELEASE.md) for uncompleted production controls.
