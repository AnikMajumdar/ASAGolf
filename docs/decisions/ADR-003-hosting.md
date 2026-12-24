# ADR-003: Hosting the dashboard and the API on Vercel

- **Status:** **Accepted and implemented (2026-12-23)**, subject to the project manager's confirmation of Vercel Hobby's use terms (below). Supersedes the 2026-12-22 proposal (Vercel for the dashboard, Render for the API).
- **Date:** 2026-12-23

## Context

- **What runs:** a Next.js dashboard and a Python API (FastAPI), on the existing Neon database, with Clerk sign-in.
- **Users:** a handful of invited UC Davis staff.
- **Constraints:** cost first (free tiers), restricted access, HTTPS, a short path to a paid tier, and no infrastructure beyond what the app needs.
- **Sprint 7 direction:** the dashboard's deployment target is Vercel.
- **New since the proposal:** Vercel now runs FastAPI apps natively on its Python runtime (`tool.vercel.entrypoint` in `pyproject.toml`, dependencies from `uv.lock`; https://vercel.com/docs/frameworks/backend/fastapi, read 2026-12-23).

## Options considered for the API

1. **A second Vercel project (Hobby, $0).** Same account and plan as the dashboard; no rewrite (an entrypoint file only). Functions start on demand. The first request after deployment took 1.6 s, including the first connection to Neon. In-memory rate limits and the connection pool are per instance.
2. **Render free ($0).** A new account; the service sleeps after 15 idle minutes and takes about a minute to wake, during which the dashboard shows "API unavailable".
3. **Render Starter ($7/month).** Always on; a payment method.
4. **One Vercel project with Services** (beta): the dashboard and the API in one deployment, the API private through a service binding. Rejected for now: a beta feature, and the price of service-binding requests on Hobby is not documented (https://vercel.com/docs/services/pricing, read 2026-12-23).

## Decision

Option 1: two Vercel Hobby projects from this repository, deployed with the Vercel CLI.

| Project | Root | Runtime | Region |
|---|---|---|---|
| `asa-golf-dashboard` | `frontend/` | Next.js 16 | `cle1` |
| `asa-golf-api` | repository root (`api/index.py`, `.vercelignore` uploads only the API) | Python 3.12, FastAPI | `cle1` |

`cle1` (Cleveland) is next to Neon's `us-east-2`. Configuration and procedures: `docs/deployment.md`.

## Consequences

- **Cost:** $0 on Hobby; no payment method, so nothing can bill. Exceeding an allowance pauses the feature (`docs/operations.md`, "Quota safety plan").
- **Use terms:** Hobby is for "personal or non-commercial use" (Vercel Terms §4). **The project manager must confirm** that an internal tool for a university team qualifies; otherwise move both projects to Pro (a $20/month platform fee with one deploying seat and $20 of usage credit; https://vercel.com/docs/plans/pro-plan, read 2026-12-23) or to another host.
- **API changes for Vercel:** `api/index.py` (entrypoint), `.python-version`, `vercel.json`, `.vercelignore`, and `ASA_GOLF_ALLOW_VERCEL_HOSTS` so each deployment answers its own Vercel host names. The app's behaviour is otherwise unchanged; `python -m asa_golf.api` still runs it anywhere.
- **Per-instance state:** rate-limit buckets and the pool live in each function instance (pool 2 + 1). Acceptable for a few users; a shared store would be needed for exact global limits (ADR-004).
- **Client addresses:** Vercel's runtime supplies them; `ASA_GOLF_TRUSTED_PROXIES` stays empty (verified in the logs).
- **Exposure:** the API's production domain is public, as any hosted API would be; every data route needs a Clerk token with a role, and the probes give no detail. Deployment URLs other than the production domains are behind Vercel Authentication.
- **Releases and rollback:** two deployments per release (API first). Instant Rollback on Hobby returns only to the immediately previous deployment; older ones can be promoted.
- **Upgrade path:** Vercel Pro (custom domains for a Clerk production instance, longer log retention, spend management), or move the API to any host that runs uvicorn (`docs/hosting-comparison.md`).
