# ADR-003: Hosting for a restricted staging deployment

- **Status:** **Proposed. Not decided.** The project manager approved a free-tier-first, restricted staging *approach*; choosing and provisioning a host needs the project manager's approval. Nothing is provisioned.
- **Date:** 2026-12-22

## Context

- **What runs:** a Next.js dashboard and a Python API, on the existing Neon database, with Clerk sign-in.
- **Users:** a handful of invited UC Davis staff.
- **Constraints:** cost first (free tiers), restricted access, HTTPS, a short path to a paid tier if needed, and no infrastructure beyond what the app needs (no Kubernetes, no separate load balancer).

## Problem

Where should the dashboard and the API run for staging, within free allowances and with predictable behaviour when an allowance is reached?

## Options considered

Researched from official documentation on 2026-12-22 (`docs/hosting-comparison.md`):
1. **Vercel Hobby (dashboard) and Render free (API).** No payment method. The API sleeps after 15 idle minutes and wakes in about a minute. Vercel Hobby is for "personal or non-commercial use".
2. **Render free for both.** No payment method. Both sleep, and the 750 free instance hours are shared.
3. **Google Cloud Run for both.** Generous free tier and short cold starts, but it needs a billing account and more set-up.
4. **Fly.io or Railway.** Small monthly credits: Fly.io needs a card, and Railway's free plan sleeps when idle.

## Recommendation (not a decision)

Option 1, after the project manager confirms that Vercel's use terms fit, and that the cold starts are acceptable for staging. Upgrade path: Render Starter ($7/month) for an always-on API.

## Consequences if accepted

- **Configuration:** `docs/deployment.md` and `docs/operations.md` give the start command, environment, health checks and quota thresholds.
- **Uptime checks:** they must use `/api/v1/livez`, so Neon can suspend and the API can sleep.
- **Cold starts:** expect them; the dashboard shows "API unavailable" until the API wakes.
