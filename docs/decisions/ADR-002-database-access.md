# ADR-002: Database access through a read-only role; owner credentials kept away from the API

- **Status:** Accepted. The read-only role was approved and applied on 2026-12-20; the `data_load` grant and the revocation of the Neon Data API grants followed on 2026-12-21 (Sprint 6).
- **Date:** 2026-12-22

## Context

- **Database:** Neon PostgreSQL holds the official dataset. Migrations and loaders need the owner role.
- **API:** it only reads.
- **Neon's own roles:** the project was found to have the Data API enabled. Its `authenticated` role had read and write access to every application table, and default privileges for future tables.

## Problem

How does the API reach the database with the least privilege, so that neither a bug nor a compromise of the API host can change data? And how are credentials kept apart?

## Options considered

1. **The owner role everywhere:** simple, but any API compromise can rewrite or delete the dataset.
2. **A dedicated read-only role for the API**, with read-only transactions on top.
3. **The Neon Data API (PostgREST) for reads:** it exposes the schema directly over HTTP; access rules would move into row-level security policies.

## Decision

- **The API's role:** `asa_golf_api_readonly`. It has SELECT on the application tables only (an explicit list; no default privileges), and is read-only by default. Its statements stop after 10 s, and it may hold at most 10 connections (`docs/security.md`).
- **Defence in depth:** every API request also runs in a read-only, repeatable-read transaction.
- **Credentials apart:** the owner's URL (`DATABASE_URL`) is used only by migrations, loaders and backups, by the database owner. The staging API refuses to start if it is present.
- **Data API:** its grants were revoked, and turning it off in the console is recommended. The project does not use it.
- **Pooling:** the API uses Neon's pooled host and a bounded pool (5 + 5 per instance). Migrations and backups use the direct host.

## Consequences

- **A new table needs a grant;** a test checks the documented grant list against the models.
- **Writes are impossible for the API,** even if its code were wrong (tested on PostgreSQL 18.7 and verified on Neon).
- **Rotation:** the read-only role's password had to be rotated before deployment (`pg_stat_statements` recorded it). Done on 2026-12-23 without recording the new one (`docs/security.md`, "Password rotation").

## Alternatives rejected

- **Owner credentials in the API,** and **the Data API with row-level security:** each widens what a single mistake can expose or change.
