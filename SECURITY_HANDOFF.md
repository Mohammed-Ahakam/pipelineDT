# Cybersecurity Handoff — ShopPulse DataOps Platform

**From:** Data Engineering team (pipeline owners)
**To:** Cybersecurity cohort
**Status:** Functional baseline — **intentionally pre-hardening**
**Classification:** Teaching lab / synthetic data only

---

## 1. Purpose of this document

ShopPulse is a working e-commerce DataOps platform built as a Data Engineering deliverable.
It is now handed to you to **audit, exploit (in a lab), and secure**.

The current codebase prioritizes clarity and reproducibility over security. Every known gap is
listed below so you can plan work, but **you are expected to find additional issues** through
your own threat modeling, static analysis, and dynamic testing. Treat this document as a
starting point, not a complete vulnerability database.

> ⚠️ **Rules of engagement**
> - Run only in an isolated lab (localhost / private Docker network).
> - All data is synthetic; do not introduce real personal data.
> - Do not attack third-party CDNs or services referenced by the dashboard.
> - Never deploy this stack on a public network as-is.
> - Keep the pipeline functional: improvements must keep `make test` green and the dashboard
>   usable. Security work is delivered through reviewed changes, not by deleting features.

---

## 2. System at a glance

| Component | Details |
|---|---|
| API / Dashboard | FastAPI + Uvicorn, port `8000`, embedded HTML/Chart.js UI |
| Scheduler | Container running `python -m src.orchestration.cli watch --interval 60` |
| Storage | Local filesystem (`data/incoming`, `bronze`, `silver`, `gold`) + SQLite `ecommerce_dw.db` |
| Secrets | `.env` / environment variables (see `.env.example`) |
| Orchestration | Typer CLI (`generate`, `run`, `watch`, `serve`, `clean`) |
| CI | GitHub Actions: tests + pipeline smoke run (no security stages yet) |
| Users | None yet — no identity provider, no roles, no sessions |

**Data flow:** external batch → landing zone → Bronze (raw + lineage) → Silver (cleaned,
quarantined) → quality gate → Gold (star schema) → API/dashboard.

**Crown jewels**

1. Customer PII (`full_name`, `email`) in Silver CSVs and the Gold `dim_customers` table.
2. Business revenue data exposed by analytics endpoints.
3. Pipeline compute and disk (unauthenticated trigger/ingestion paths).
4. Integrity of the quality gate and warehouse (fake data = fake decisions).

**Trust boundaries**

```
Browser ──HTTP──▶ FastAPI ──filesystem/SQLite──▶ ./data
Browser ──JS────▶ Third-party CDNs (Tailwind, Chart.js)
Host    ──bind mount──▶ Containers (app, scheduler)
```

---

## 3. How to run the target

```bash
python -m pip install -r requirements.txt
python -m src.orchestration.cli generate --orders 600 --events 1800
python -m src.orchestration.cli run
python -m src.orchestration.cli serve          # http://localhost:8000

# or the full stack
docker compose up --build -d
```

Useful reconnaissance commands:

```bash
curl http://localhost:8000/openapi.json          # endpoint inventory
curl http://localhost:8000/api/v1/health
curl http://localhost:8000/api/v1/metrics/quality
docker inspect shoppulse-dataops-api | findstr -i "env"
docker compose config                            # rendered secrets
```

---

## 4. Findings register (known baseline)

Severity is qualitative for a public deployment. Each finding is followed by a recommended
remediation and acceptance criteria. IDs are stable — reference them in your pull requests.

---

### SEC-01 — Unauthenticated analytics and quality endpoints

- **Severity:** High (confidentiality)
- **Location:** `src/api/app.py` — `GET /api/v1/metrics/quality`, `/analytics/*`
- **Evidence:** No dependency enforces authentication on read routes. Even when
  `REQUIRE_INGEST_AUTH=true`, only write routes call `verify_api_key`.
- **Impact:** Anyone who can reach the port can enumerate revenue, order volume, category
  performance, session counts and internal quality metrics.
- **Remediation:** Require authenticated sessions/API tokens for all `/api/v1/*` routes
  (health may stay public), enforce authorization per route, return `401` before data access.
- **Acceptance:** Anonymous requests to every analytics/quality route return `401`; an
  authenticated dashboard still renders all charts; tests cover both cases.

---

### SEC-02 — Authentication is optional, shared, and static

- **Severity:** High
- **Location:** `config/settings.py` (`require_ingest_auth`, `ingest_api_key`),
  `docker-compose.yml`, `.env.example`, `src/api/app.py` (`verify_api_key`)
- **Evidence:** Defaults are `REQUIRE_INGEST_AUTH=false` and
  `INGEST_API_KEY=dev-ecom-ingest-key-1234`. When enabled, one static key grants all write
  operations; comparison uses `!=`; there is no rotation, scoping, expiry, hashing or audit.
- **Impact:** Complete bypass of write protection by default; single-key compromise grants
  ingestion and pipeline-trigger rights with no attribution.
- **Remediation:** Deny-by-default auth, per-client credentials stored in a secret manager,
  hashed at rest, constant-time comparison, scopes/roles, rotation and revocation.
- **Acceptance:** No shared static key in the repo; unauthenticated writes rejected; key
  rotation documented and tested; failed attempts logged.

---

### SEC-03 — Committed development secrets and dead credential config

- **Severity:** High
- **Location:** `.env.example`, `docker-compose.yml`, `config/settings.py`
  (`jwt_secret`, `admin_user`, `admin_password`)
- **Evidence:** Placeholder-but-real-looking secrets (`supersecret-dev-jwt-key-change-me`,
  `admin123`) are committed and injected via Compose. JWT/admin settings are **not wired to
  any feature** — dead config that can mislead operators.
- **Impact:** Credential reuse, false sense of implemented auth, secret sprawl in image
  metadata (`docker inspect`).
- **Remediation:** Remove real-looking secrets from the repo, generate at deploy time, load
  from a secret manager, implement the features or delete the unused settings, add secret
  scanning to CI.
- **Acceptance:** Secret scan reports zero findings; `.env.example` contains only clearly
  invalid placeholders; no unused auth config remains.

---

### SEC-04 — Unauthenticated pipeline trigger enables denial of service

- **Severity:** High (availability/integrity)
- **Location:** `src/api/app.py` — `POST /api/v1/pipeline/run`; `src/orchestration/cli.py`
  (`run_pipeline`)
- **Evidence:** One request executes the full ETL synchronously. No authentication by
  default, no rate limit, no concurrency lock, no queue. The scheduler runs the same pipeline
  against the same files with no coordination.
- **Impact:** CPU/disk exhaustion, overlapping runs, corrupted or partially written
  Silver/Gold snapshots, dashboard outage.
- **Remediation:** Authenticate/authorize triggers, rate-limit, serialize runs with a lock or
  job queue, make execution asynchronous with status polling, add resource limits.
- **Acceptance:** Concurrent trigger attempts cannot run two pipelines simultaneously;
  repeated calls are throttled; unauthorized calls are rejected; a run-status endpoint exists.

---

### SEC-05 — Under-validated, unauthenticated ingestion (tampering + CSV injection)

- **Severity:** High (integrity)
- **Location:** `src/api/app.py` — `POST /api/v1/ingest/orders`, `OrderPayload`
- **Evidence:** Auth disabled by default; no batch-size cap; `quantity`, prices and strings
  have no upper/lower bounds or allowlists; client controls `order_id`, status and payment
  method; values are written verbatim to CSV via pandas.
- **Impact:**
  - Fabricated sales inflate revenue KPIs and quality metrics (data poisoning).
  - CSV formula injection: strings beginning with `=`, `+`, `-`, `@` execute when the export
    is opened in spreadsheet software (data exfiltration/RCE via DDE in some setups).
  - Oversized batches exhaust disk/memory.
- **Remediation:** Auth + quotas; Pydantic bounds (`ge`, `le`, `max_length`); allowlists for
  status/payment; server-side ID generation or idempotency keys; neutralize spreadsheet
  formulas on export; cap batch size and request body size.
- **Acceptance:** Invalid payloads rejected with `422`; lead-character neutralization tested;
  duplicate/idempotent submissions do not double-count revenue; quota enforced.

> Demonstration payload (lab only):
> `{"order_id":"ORD-1","customer_id":"CUST-0001","product_id":"PROD-101",`
> `"quantity":1,"unit_price":1,"total_amount":1,"payment_method":"=1+1"}`

---

### SEC-06 — Plaintext PII and missing data lifecycle controls

- **Severity:** High (privacy/compliance)
- **Location:** `data/silver/silver_customers.csv`, `data/silver/quarantine/*`,
  `data/gold/ecommerce_dw.db` (`dim_customers`), `src/processing/silver.py`
- **Evidence:** Names and emails are stored in clear text with no encryption, masking,
  retention limit or access control. Quarantine retains malformed emails. `./data` is
  bind-mounted read-write into both containers.
- **Impact:** PII disclosure via host compromise, backups, snapshots or container escape;
  GDPR-style retention violations.
- **Remediation:** Minimize fields; tokenize/hash emails; encrypt at rest; restrict file
  permissions; retention and purge job; separate quarantine access; document lawful basis.
- **Acceptance:** Email field unreadable without a key; retention policy enforced by a job;
  `data/` not world-readable; DSAR/erasure procedure documented.

---

### SEC-07 — Container and transport hardening gaps

- **Severity:** Medium
- **Location:** `Dockerfile`, `docker-compose.yml`
- **Evidence:** Runs as root; base image tag not digest-pinned; no multi-stage build; no
  `read_only`, `cap_drop`, seccomp or resource limits; HTTP only (no TLS); port published on
  `0.0.0.0`; both services share a read-write data volume.
- **Impact:** Larger blast radius after RCE, image supply-chain drift, credential/data
  exposure on shared networks, container breakout impact.
- **Remediation:** Non-root user, digest pinning, multi-stage/minimal base, read-only root FS,
  `cap_drop: [ALL]`, `no-new-privileges`, CPU/memory limits, TLS reverse proxy, private
  network exposure only.
- **Acceptance:** Containers run as UID ≠ 0; `docker scout`/`trivy` criticals resolved or
  accepted; TLS terminates in front of the API; limits verified under load.

---

### SEC-08 — Frontend supply chain and missing security headers

- **Severity:** Medium
- **Location:** `src/api/app.py` (`DASHBOARD_HTML`)
- **Evidence:** Tailwind and Chart.js load from public CDNs without Subresource Integrity;
  no CSP, HSTS, `X-Content-Type-Options`, `Referrer-Policy` or frame protection; inline
  script requires CSP nonce/hash work.
- **Impact:** CDN compromise or DNS hijack executes attacker JS in the dashboard origin;
  clickjacking and MIME-sniffing risks.
- **Remediation:** Vendor/pin dependencies locally with SRI, add a strict CSP with nonces,
  add security headers middleware, consider `frame-ancestors 'none'`.
- **Acceptance:** Dashboard renders with CSP enforced and no console violations; external
  scripts carry SRI or are served locally; header scan passes.

---

### SEC-09 — No audit logging or security monitoring

- **Severity:** Medium (detection/response)
- **Location:** throughout `src/api/app.py`, `src/orchestration/cli.py`
- **Evidence:** Ingest and trigger actions are not logged with identity, source IP or
  outcome; analytics handlers swallow SQLite errors; no metrics, alerts or log integrity
  controls.
- **Impact:** Tampering and abuse are undetectable; incident response has no timeline.
- **Remediation:** Structured JSON audit logs (who/what/when/result), request IDs, failed-auth
  alerting, Prometheus metrics, log shipping and retention, tamper-evident storage.
- **Acceptance:** Every write/trigger produces an audit event; failed auth is alerted; logs
  survive restart and are access-controlled; a demo incident can be reconstructed.

---

### SEC-10 — CI has no security stages

- **Severity:** Medium (process)
- **Location:** `.github/workflows/dataops-ci.yml` (explicit TODO block)
- **Evidence:** Only tests and a pipeline smoke run. No secret scan, SAST, dependency audit or
  container scan.
- **Impact:** Vulnerabilities and leaked secrets merge unnoticed.
- **Remediation:** Add gitleaks/trufflehog, bandit/semgrep, pip-audit, trivy; fail on
  high/critical; publish reports as artifacts; add a Dependabot policy.
- **Acceptance:** CI fails on a deliberately introduced secret/known-vulnerable dependency;
  security reports are visible on each PR.

---

### SEC-11 — Unbounded landing zone and file trust

- **Severity:** Medium
- **Location:** `src/ingestion/bronze.py`, `src/data_generator/generator.py`
- **Evidence:** Bronze ingests every matching file in `data/incoming` with no size, count,
  encoding or content validation; JSONL lines are parsed into memory; no archive/zip
  inspection.
- **Impact:** Memory/CPU exhaustion, parser crashes, storage exhaustion; malformed files can
  silently degrade the warehouse.
- **Remediation:** Enforce file size/count quotas, allowlisted extensions, streaming parsers,
  schema checks before load, checksum/manifest tracking, quarantine invalid files, retention.
- **Acceptance:** Oversized or invalid files rejected with an alert; ingestion memory bounded;
  a manifest records accepted/rejected files.

---

### SEC-12 — Weak numeric and timestamp constraints

- **Severity:** Medium
- **Location:** `src/api/app.py` (`OrderPayload`), `src/processing/silver.py`
- **Evidence:** `quantity` accepts zero/negative; prices accept `inf`/`nan` semantics and
  arbitrary ranges; `status`/`payment_method` are free strings; timestamps are arbitrary
  strings validated only later by `fromisoformat`.
- **Impact:** Business-logic abuse (negative quantities), inconsistent analytics, downstream
  conversion failures, quality-gate manipulation.
- **Remediation:** `ge`/`le` constraints, finite-number validation, enums, max lengths,
  timestamp bounds (not in the future), currency/precision rules.
- **Acceptance:** Boundary tests reject invalid values with `422`; enums documented in
  OpenAPI; Silver rules mirror API constraints.

---

### SEC-13 — Unused admin/JWT configuration surface

- **Severity:** Low
- **Location:** `config/settings.py`, `.env.example`
- **Evidence:** `admin_user`, `admin_password`, `jwt_secret` exist but no login, JWT issuance
  or admin route uses them.
- **Impact:** Confusing attack surface and future insecure implementation risk.
- **Remediation:** Remove dead settings, or implement a real identity flow with hashed
  passwords (Argon2/bcrypt), short-lived tokens and refresh rotation.
- **Acceptance:** Settings are either fully implemented and tested or deleted; no unused
  credential variables remain.

---

### Non-findings (verified baseline, keep it that way)

- **SQL injection:** current analytics use static SQL against views with no user input in the
  query string. Preserve this property — never interpolate request parameters into SQL.
- **Path traversal (ingestion):** the landing filename is server-generated (timestamp); the
  client cannot choose a path. If you add uploads, validate names and confine paths.
- **Stored XSS (dashboard):** data is injected via `innerText`/template with API numbers;
  audit again if you render free text.

---

## 5. STRIDE threat model (starting point)

| Threat | Scenario | Relevant findings |
|---|---|---|
| **S**poofing | No identity on write routes; shared static key | SEC-01, SEC-02 |
| **T**ampering | Fabricated orders poison revenue and quality metrics | SEC-04, SEC-05, SEC-12 |
| **R**epudiation | No audit trail for ingest/trigger actions | SEC-09 |
| **I**nformation disclosure | Open analytics; plaintext PII; secrets in image metadata | SEC-01, SEC-03, SEC-06 |
| **D**enial of service | Repeated pipeline triggers; unbounded ingestion | SEC-04, SEC-11 |
| **E**levation of privilege | One key grants all write operations; root containers | SEC-02, SEC-07 |

---

## 6. Suggested delivery plan

**Phase 0 — Baseline (evidence first)**
- Run the stack, capture endpoint inventory (`/openapi.json`), quality report and screenshots.
- Run `bandit -r src config`, `pip-audit`, `gitleaks detect`, `docker compose config`,
  `docker inspect`. Store outputs under `docs/security/baseline/`.

**Phase 1 — Identity and secrets (SEC-01, SEC-02, SEC-03, SEC-13)**
- Introduce deny-by-default auth; secret manager/env injection; remove dead credentials.
- Acceptance: anonymous reads/writes rejected, dashboard works after login, secret scan clean.

**Phase 2 — Input and availability (SEC-04, SEC-05, SEC-11, SEC-12)**
- Bounds, enums, quotas, idempotency, CSV-injection neutralization, run serialization/queue.
- Acceptance: fuzz/abuse tests show bounded behavior; metrics stable under load.

**Phase 3 — Data protection (SEC-06, SEC-07)**
- Minimize/tokenize PII, encryption at rest, retention/purge, filesystem permissions.
- Acceptance: no readable email in artifacts without a key; purge job demonstrated.

**Phase 4 — Platform and supply chain (SEC-07, SEC-08, SEC-10)**
- Non-root containers, limits, TLS, headers/CSP/SRI, CI security gates.
- Acceptance: hardened image scan, header scan, CI blocks injected regressions.

**Phase 5 — Detection and response (SEC-09)**
- Audit logs, metrics, alerting, incident runbook, tabletop exercise.
- Acceptance: reconstruct a simulated tampering incident end-to-end.

> Any new findings you add should follow the same format: ID, severity, evidence, impact,
> remediation, acceptance, owner.

---

## 7. Verification checklist for your final demo

```bash
# Functional regression (must stay green)
python -m unittest discover -s tests -v
python -m src.orchestration.cli generate --orders 200 --events 500
python -m src.orchestration.cli run

# Security evidence
bandit -r src config
pip-audit -r requirements.txt
gitleaks detect --source .
trivy image shoppulse-dataops-api:latest
curl -i http://localhost:8000/api/v1/analytics/daily-sales   # expect 401 after Phase 1
docker compose config | findstr -i "secret\|password\|key"  # expect no real values
```

**Definition of done**

1. Every High finding has a documented fix, test and evidence.
2. Regression suite and pipeline smoke run pass.
3. No secrets, default credentials or plaintext PII in the repository or image layers.
4. CI blocks secrets, high SAST findings, known-vulnerable dependencies and critical image
   CVEs.
5. A short incident-response runbook and audit-log demo are delivered.
6. The dashboard remains functional and the Data Engineering semantics are unchanged.

---

## 8. Deliverables expected from the cybersecurity team

- Updated findings register (this file or an external tracker) with status and evidence.
- Hardened code/configuration via reviewed pull requests.
- Security test suite additions (auth, input validation, headers, rate limits).
- CI security stages with published reports.
- Before/after architecture and risk summary for the final presentation.
- A concise executive report: top risks, residual risks, and operational recommendations.

---

## 9. Contacts & ownership

| Area | Owner |
|---|---|
| Pipeline semantics, data contracts, KPI definitions | Data Engineering duo |
| Authentication, secrets, container/network hardening | Cybersecurity team |
| CI security gates and incident runbook | Cybersecurity team, reviewed by Data Engineering |

Questions about intended behavior (`quality gate`, star schema, quarantine rules) should be
resolved with the Data Engineering owners **before** changing semantics.

---

*This handoff is intentionally honest about weaknesses. Do not “fix” findings by disabling
features or deleting tests — the goal is a demonstrably more secure platform with the same
DataOps behavior.*
