# ASA Golf: Guide for the Club's Administrator

What running ASA Golf involves, without the code. Technical detail is linked where it lives. The member-facing guide is `docs/club-guide.md`.

## The accounts behind the service

All on free plans, owned by the project manager. Whoever administers ASA Golf needs access to them; keep their passwords in a password manager.

| Account | What it holds | Used for |
|---|---|---|
| **Clerk** (clerk.com), application "ASA Golf" | Members' sign-in accounts | Seeing, banning or removing accounts; making someone an administrator |
| **Vercel** (vercel.com), projects `asa-golf-dashboard` and `asa-golf-api` | The website and the data service | Deployments, rollback, logs, usage |
| **Neon** (neon.tech), the ASA Golf project | The database | Usage, restoring the database, passwords |
| **GitHub** (github.com/AnikMajumdar/ASAGolf) | The code, the uptime monitor and the daily backups | Emails about failures, backup files, approving changes |

## Routine

| When | What | Where |
|---|---|---|
| When an email arrives | "Uptime monitor" failed: follow `docs/runbooks/incident-response.md`, "Outage". "Database backup" failed: `docs/runbooks/troubleshooting.md` | GitHub notifications |
| Weekly | Glance at the number of accounts: the current Clerk plan allows 100 | Clerk dashboard → Users |
| Monthly | Usage below 75% of each allowance (`docs/operations.md`, "Quota safety plan") | Vercel → Usage; Neon → the project's usage |
| Quarterly | Download the latest backup and keep it somewhere safe (GitHub keeps them 90 days) | GitHub → Actions → "Database backup" |
| After 60 days without changes to the code | GitHub pauses the monitor and the backups: re-enable both | GitHub → Actions → each workflow → "Enable workflow" |

## Members and access

- **Anyone can register** and read the golf data; nobody needs approving. Members cannot give themselves more access.
- **Remove someone:** Clerk → Users → the person → Ban (reversible) or Delete.
- **Administrators:** for now **every account is an administrator** (the project manager's decision, 2026-12-24). Administrators can see the service's technical status; there is nothing else to administer in the dashboard itself. To go back to administrators chosen one by one, follow `docs/deployment.md`, "Accounts and access", before anything administrative is added.
- **Close registration** (for example during abuse): the same section.
- **Spam accounts:** delete them in Clerk; if many appear, close registration temporarily.

## When something is wrong

| Situation | Who acts | Where |
|---|---|---|
| The site is down | Administrator, then a developer if a release caused it | `docs/runbooks/incident-response.md`, "Outage" |
| A figure looks wrong | A developer, after checking the official source | `docs/runbooks/data-ingestion.md`, "Correcting data" |
| A password or key may have leaked | Administrator, at once | `docs/runbooks/incident-response.md`, "Contain" |
| The database must be restored | Administrator with a developer, after the project manager approves | `docs/runbooks/backup-and-restore.md` |

## Changes and new data

- **New results** are added by a developer from approved official sources only (`docs/runbooks/data-ingestion.md`). Which sources are approved is a project manager decision (`docs/data-sources.md`); the open decisions for 2023-24 onward are in `docs/historical-seasons-2023-27.md`.
- **Code changes** go through a pull request with passing checks and are released as in `docs/deployment.md`.

## Costs

ASA Golf costs nothing to run today. Nothing is billed automatically: if a free allowance runs out, the affected service pauses (Vercel, Neon) or refuses new sign-ups (Clerk) rather than charging. What would cost money, and why it might become necessary, is in `docs/sprint-8-operational-deployment.md`, "Hosting costs and free-tier limits". Never upgrade a plan without the project manager's approval.
