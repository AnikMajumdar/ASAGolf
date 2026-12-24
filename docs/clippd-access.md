# ASA Golf: Clippd Data Access

## Status (2026-12-24)

- **Unchanged since 2026-12-20:** no reply from Clippd is recorded, and it is still not recorded whether the request was sent (checked again in Sprint 8: no document or log entry says so). Collection stays paused; no permission is assumed. The project manager has been asked to confirm (`docs/historical-seasons-2023-27.md`, "Decisions for the project manager").
- **Why it matters now:** Clippd is the only route to complete results for 2023-24, 2025-26 and 2026-27; official UC Davis sources have no result documents for them.
- **Follow-up:** a short follow-up is drafted below for the project manager's review. It is **not sent**: the development agent sends no external correspondence.
- **Fallback:** official UC Davis sources remain the approved fallback (PM decision 2026-12-20; `docs/data-sources.md`, "Source register"). They cannot fill 2023-24 onward (coverage audit), so that gap stays open until Clippd answers or the PM approves another official source.

### Earlier status (2026-12-18)

- **Request approved for sending, not yet confirmed sent.** The project manager reviewed the draft below and will send it from an official UC Davis account (2026-12-18).
  - The development agent does not send email on the program's behalf.
  - Until Clippd replies in writing, **no API permission is assumed**: no key, no endpoint use, and no change to the pause below.
- **Automated collection stays paused** (project manager decision, 2026-12-18) until Clippd grants Partner API access or written permission. Ingestion only parses the pages already saved for two 2025 events.
- **Independent work:** none of the historical (2021-23) work depends on Clippd. It uses official UC Davis documents only.

## Contacts

| Purpose | Contact | Source |
|---|---|---|
| General enquiries and permissions | support@clippd.com, or Clippd Limited, 11 Bear Street, London WC2H 7AS, United Kingdom | Terms of Service §17.6 "Contact Information" (read 2026-12-18) |
| Partner API | `partner.scoreboard.clippd.com`. Every endpoint needs a Bearer API key issued by Clippd (401 without one) | Checked 2026-12-18 |

## What the Terms of Service allow today

- **§5.1:** a personal, non-commercial licence only.
- **§5.2:** no reproduction, distribution or derivative works of the Service.
- **§6:** the Service's materials, including its data, belong to Clippd or its licensors. Nothing may be used "except as expressly authorized by Clippd".
- **§10.3:** no access through "spiders, robots, crawlers, and data mining tools" other than Clippd's own.
- **§10.7:** no selling or transferring access to, or any of, the materials.
- **§11:** the Terms can be amended only by a written agreement signed by authorised representatives of both parties.
  - Permission should therefore come in writing from an authorised Clippd representative, ideally as a signed data-use agreement.
  - A support reply alone may not be enough.
- **`robots.txt`:** returns 404, which grants nothing.

## What to ask for, in writing

1. A Partner API key, or written permission, for UC Davis women's golf (Clippd team 3540): results from 2023-24 onward and future events.
2. The permitted endpoints, and any rate limits for automated access.
3. Storage: may results and derived data be kept in the program's own database, and for how long?
4. Use: internal coaching analytics for UC Davis staff and athletes only, with no public redistribution. Is attribution required?
5. Competitor data: other schools are stored at team level only, with no other school's player data. Is that acceptable?
6. Pages already saved: may the pages saved for two 2025 events (tournaments 232994 and 234273) be kept and used, or must they be deleted?

## Request log

| Date | Event | By | Outcome |
|---|---|---|---|
| 2026-12-18 | Terms of Service reviewed: §10.3 prohibits crawlers | Development agent | Collection paused by the PM |
| 2026-12-18 | Partner API checked: every endpoint returns 401 without a key | Development agent | No key |
| 2026-12-18 | Contact identified (ToS §17.6); request drafted below | Development agent | Draft ready |
| 2026-12-18 | Draft reviewed; the PM will send it from an official UC Davis account | PM | Not yet confirmed sent |
| 2026-12-20 | The PM has no reply from Clippd | PM | Waiting; collection stays paused |
| 2026-12-22 | Follow-up drafted (below) for the PM's review; not sent | Development agent | Awaiting the PM |
| 2026-12-24 | Sprint 8 check: still no record that the request was sent; PM asked to confirm, and to send the request (or the follow-up) | Development agent | Awaiting the PM |
| | Request sent (record the date, sender and recipient) | PM | |
| | Clippd's response (record who replied, what is permitted and any restrictions) | | |

Update this log when the request is sent and when Clippd replies. Record who replied, what was permitted and any restrictions. Store any signed agreement outside the repository.

## Draft request

> **Subject:** Partner API access for UC Davis Women's Golf performance analytics
>
> Hello Clippd team,
>
> I am writing on behalf of the UC Davis Women's Golf program. We are building an internal performance-analytics tool for our coaching staff and student-athletes. We would like to use Clippd Scoreboard results for UC Davis women's events (Clippd team 3540) from the 2023-24 season onward.
>
> Before we reviewed your Terms of Service, we saved the public result pages of two 2025 events (tournaments 232994 and 234273) and a few related pages. Once we read §10.3, we stopped all collection, and we have collected nothing since. We would now like to ask:
>
> 1. Could you issue a Partner API key for this use, or give written permission for limited automated access?
> 2. Which endpoints and rate limits should we use?
> 3. May we store the results, and data we derive from them, in our own database? Are there retention limits?
> 4. The tool is internal: UC Davis coaches, staff and athletes only. We will not redistribute the data publicly. Do you require attribution?
> 5. We keep other schools' results at team level only, with no other school's player data. Is that acceptable?
> 6. May we keep and use the pages already saved for the two 2025 events, or should we delete them?
>
> We are happy to give more detail or to sign a data-use agreement.
>
> Thank you,
> [Name], [Title], UC Davis Women's Golf, [official email]

## Draft follow-up (for the project manager's review; not sent)

Send it only if the original request was sent and about two weeks have passed without a reply. Otherwise send the original request first and record it in the log above.

> **Subject:** Following up: Partner API access for UC Davis Women's Golf (team 3540)
>
> Hello Clippd team,
>
> I am following up on my message of [date of the original request] about Partner API access, or written permission, for UC Davis Women's Golf results on Clippd Scoreboard (team 3540) from the 2023-24 season onward.
>
> In short: we are building an internal analytics tool for our coaching staff; we keep other schools' results at team level only; and we have collected nothing from Clippd since reading your Terms of Service. We would value a written answer on access, storage and attribution, and on whether we may keep the pages already saved for two 2025 events (tournaments 232994 and 234273).
>
> If someone else handles partner requests, I would be grateful for their contact. We are glad to sign a data-use agreement.
>
> Thank you,
> [Name], [Title], UC Davis Women's Golf, [official email]
