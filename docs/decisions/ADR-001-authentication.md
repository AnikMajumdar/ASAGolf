# ADR-001: Authentication with Clerk, verified by the API

- **Status:** Accepted. The project manager chose Clerk on 2026-12-20 and confirmed it for Sprint 6. The Clerk application itself is not created yet.
- **Date:** 2026-12-22

## Context

The API and dashboard show analytics about named student-athletes. Before anything is shared beyond one machine, every request must come from a known, authorized person. The project has no identity system of its own and should not build one (passwords, resets, sessions, MFA).

## Problem

Which identity provider signs users in? And how does the API decide, without trusting the browser, who a request comes from and what that person may see?

## Options considered

1. **Clerk**, with the API verifying Clerk-signed JWTs from a JWT template (`aud`, roles, player id).
2. **The university's identity provider (OIDC/SAML)**. It is strong for staff, but it needs a campus IT integration request, and roles still have to live somewhere.
3. **Auth.js or a custom login** in the dashboard. That means storing credentials and sessions ourselves: more risk, more code.
4. **Host-level protection only** (password-protected deployments). There are no per-user roles, and it is not on free plans (`docs/hosting-comparison.md`).

## Decision

- **Clerk** signs users in. Sign-up was invite-only; since 2026-12-23 it is open. Until 2026-12-24 a new account saw no data until an admin gave it a role; since Sprint 8 the API gives every verified token the `member` role (`ASA_GOLF_OIDC_DEFAULT_ROLE=member`), so every account reads the golf data and only `admin` needs a role in Clerk. Since later on 2026-12-24 the project manager has made every account an administrator for now (`member,admin`); `admin` can be a default only together with `member`. Roles live in each user's **public** metadata (writable only by Clerk's dashboard and backend).
- **The dashboard's server** asks Clerk for a token from the `asa-golf-api` template and sends it to the API as a bearer token. The browser never calls the API.
- **The API** verifies every token itself (`asa_golf/api/security.py`):
  - a signature from Clerk's published keys (RS256/ES256), with keys cached 5 minutes and refreshed for unknown key ids;
  - exact issuer and audience, expiry with 30 s leeway, a bounded lifetime (default 15 min), and optionally `azp`;
  - the roles and player id from verified claims only.
- **Authorization** is the API's own: central rules, deny by default (`asa_golf/api/authorization.py`, ADR-002 for data access).
- **Configuration** is provider-independent (standard OIDC/JWKS settings), so a university provider could replace Clerk without code changes.

## Consequences

- The API never holds a Clerk secret, and a misconfiguration stops start-up.
- **Revocation latency:** a removed role keeps working at most one token lifetime (60 s with the template; capped at 15 min by the API).
- **External dependency:** Clerk's free plan has a fixed 7-day session; if Clerk is down, sign-in is down (`503 authentication_unavailable` while its keys cannot be fetched).
- **Not yet tested live:** tests use a local test identity provider. Wiring the dashboard to Clerk's SDK waits for the Clerk application (`frontend/README.md`).

## Alternatives rejected

- **Trusting a role or user id sent by the dashboard:** any compromise of the dashboard, or a forged request, would become full access.
- **Reading tokens from cookies:** it adds CSRF exposure, for nothing, as the browser never calls the API.
- **HMAC-signed tokens:** a shared secret in two places, and algorithm-confusion risk.
