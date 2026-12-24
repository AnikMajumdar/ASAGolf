# ASA Golf Documentation

Start with the repository's `README.md` for setup. This page lists every document and what it is for.

**Using or running the service (no code):** [club-guide.md](club-guide.md) for members (registering, signing in, what the pages show) and [administrator-guide.md](administrator-guide.md) for the club's administrator (accounts, routine checks, what to do when something breaks).

## Understand the system

| Document | What it covers |
|---|---|
| [architecture.md](architecture.md) | Six diagrams: system, dashboard and API, authentication and authorization, database entities, ingestion, deployment; and a module map |
| [data-dictionary.md](data-dictionary.md) | Every table, identity rules, provenance, load history and data version, data-quality flags, missing data, and where each dashboard figure comes from |
| [analytics.md](analytics.md) | Analytics methodology: metric definitions, formulas, statistical methods, limitations |
| [api/api-contract.md](api/api-contract.md) | The API contract (v1.4): routes, parameters, responses, errors |
| [data-sources.md](data-sources.md) | The source register, coverage audit, roster completeness, known discrepancies, ingestion rules |
| [historical-round-totals.md](historical-round-totals.md) | The 2021-23 round-total dataset: validation, identity decisions, every event's status |
| [historical-seasons-2023-27.md](historical-seasons-2023-27.md) | 2023-24, 2025-26 and 2026-27: the inventory from official sources, the gaps, and the source decisions they need |
| [validation-2025.md](validation-2025.md) | The 2025 data checked against official recaps; the statistical methods review |
| [dashboard-requirements.md](dashboard-requirements.md), [design-system.md](design-system.md) | What the dashboard shows and how it looks |

## Run and operate it

| Document | What it covers |
|---|---|
| [operations.md](operations.md) | Every environment variable, health checks, logs, monitoring, the quota safety plan, scaling, proxies |
| [deployment.md](deployment.md) | The Vercel deployment: URLs, configuration, deploying, accounts and administrators, releasing, rollback |
| [hosting-comparison.md](hosting-comparison.md) | Free-tier hosting options from official sources (2026-12-22), with the update that led to ADR-003 |
| [performance.md](performance.md) | Load tests (method, results, staging targets) and the per-route benchmark against Neon |
| [security.md](security.md) | Threat model, Clerk set-up, roles and the access-control matrix, database roles, secrets, network rules, logging, limitations |
| [runbooks/local-development.md](runbooks/local-development.md) | Setting up and running everything on a laptop |
| [runbooks/database-migrations.md](runbooks/database-migrations.md) | Writing, rehearsing and applying migrations; the record of applied migrations |
| [runbooks/data-ingestion.md](runbooks/data-ingestion.md) | Running loaders, adding official data, handling failed loads, correcting data |
| [runbooks/backup-and-restore.md](runbooks/backup-and-restore.md) | The backup strategy, the automated daily backups, taking, verifying and restoring backups; the record of backups |
| [runbooks/troubleshooting.md](runbooks/troubleshooting.md) | Symptoms, causes and fixes |
| [runbooks/incident-response.md](runbooks/incident-response.md) | Leaked credentials, unexpected data changes, unauthorized access, outages |

## Work on it

| Document | What it covers |
|---|---|
| [contributing.md](contributing.md) | Project rules, branches, commits, pull requests, required checks, branch protection, code standards |
| [testing.md](testing.md) | Test layers, how to run them, coverage gates |
| [decisions/](decisions/) | Architecture decision records: [authentication](decisions/ADR-001-authentication.md), [database access](decisions/ADR-002-database-access.md), [hosting on Vercel](decisions/ADR-003-hosting.md), [rate limiting and caching](decisions/ADR-004-rate-limiting.md) |
| [clippd-access.md](clippd-access.md) | Clippd's terms, the access request, its log, and the drafted follow-up |

## Status and history

| Document | What it covers |
|---|---|
| [sprint-8-operational-deployment.md](sprint-8-operational-deployment.md) | Sprint 8: the operational deployment for the club: baseline, open registration, backups and monitoring, data, tests, costs, rollout, final report |
| [sprint-7-mvp.md](sprint-7-mvp.md) | Sprint 7: the deployed MVP: audit, plan, feature inventory, architecture, tests, open items and next priorities |
| [sprint-6-audit.md](sprint-6-audit.md) | Sprint 6: production-readiness findings, what was done, its closure (2026-12-23), decisions for the project manager |
| [project-summary.md](project-summary.md) | Project history across sprints, data loaded, Clippd and roster notes, gotchas |
| [screenshots/](screenshots/) | Dashboard screenshots at three screen sizes |

Moved: `api-proposal.md` is now `api/api-contract.md`, and `api-security.md` is now `security.md` (pointers remain at the old paths).
