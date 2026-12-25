# ADR-012 — The pipeline schedules its own next attempt

- **Status:** accepted
- **Date:** 2026-12-13

## Context

The Pipeline is scheduled six times a day, every two hours from 12:37 UTC.
Tomorrow's prices are published around 12:45 Brussels time. ADR-002 accepted
that GitHub starts scheduled runs hours late. In December 2026 it got worse:

- **Slots fired:** one or two of the six a day, sometimes none (9 December).
- **How late:** the slot meant for the afternoon often started between 03:00
  and 06:00 UTC the next morning.
- **The effect:** tomorrow's prices reached the warehouse the morning after.
  The freshness check, which expects today's prices by Brussels midnight
  (ADR-007), failed on 2, 10 and 11 December (incident #80).

The data was late, not wrong. But for anyone opening the app after midnight
the day's prices were missing, so the alert was right.

More slots would not help: six are already defined and most are dropped.

## Decision

**A run that ends before tomorrow's prices are built schedules the next
attempt itself.**

- **The rule** (`flows/handover.py`, Brussels time): before 13:15, try at
  13:15; from 13:15 to 20:00, retry every 45 minutes; from 20:00, stop.
- **The Pipeline's last step** prints that time. A small job then dispatches
  the **Auction wait** workflow with it.
- **Auction wait** sleeps until that time and dispatches the Pipeline with
  `skip_if_done`. A job may last six hours, so a longer wait sleeps as long as
  it may and dispatches itself again with the same target.
- **`workflow_dispatch` does not go through the scheduler that drops runs.**
  It is one of the two events the job's own token may trigger, so no
  personal token or outside service is needed.
- **One waiter at a time.** Auction wait cancels a wait still sleeping when
  a newer one arrives. The Pipeline keeps its own concurrency group, so a
  dispatched run queues behind a running one.

## Alternatives considered

- **More cron slots.** Free, but they are dropped like the six there already
  are.
- **An external scheduler calling `workflow_dispatch`** (review item 7.3b).
  On time, but it is a new service, and it needs a token with `actions:
  write` stored outside GitHub.
- **A Prefect Cloud schedule.** It needs a deployment, which ADR-002 rules out.
- **Relax the freshness check to the morning.** It would turn the alert
  green while the app still lacks the day's prices at midnight.

## Consequences

- **Any one fired slot is enough.** As long as GitHub fires one slot a day,
  at any hour, tomorrow's prices are loaded that afternoon, a few minutes
  after 13:15 Brussels.
- **The cost is runner time spent sleeping,** which is free for a public
  repository. Warehouse compute is unchanged: the dispatched run skips when
  the prices are already built, like a scheduled attempt.
- **A failed Auction wait opens no incident.** The freshness check still
  reports a day whose prices never arrive.
- **The rule stops at 20:00 Brussels.** A later auction is left to the
  scheduled slots and the freshness check, so a stuck publisher cannot start
  runs all night.

## Amendment (2026-12-15): three things the first two days showed

1. **The time was read from stdout.** On 13 Dec, MotherDuck printed its
   compute-limit warning to stdout. The workflow took that text for the time,
   and the wait it started failed. Python now writes `at=…` to
   `$GITHUB_OUTPUT` itself, and stdout is not captured.
2. **Every retry was a full refresh,** loads and a dbt build, even when the
   missing zones were still unpublished. That is how the compute limit was
   reached. A retry from Auction wait now first asks ENTSO-E, with one small
   A44 request per missing zone, and exits in seconds until something is
   published (`--only-when-published`). If ENTSO-E cannot be asked, the run
   refreshes, as the other checks do. Scheduled runs keep the full refresh:
   they also bring the measured data.
3. **A failed run ended the day's retries.** On 14 and 15 Dec a transient
   ENTSO-E error (HTTP 599) failed the run at 13:30. The hand-over only ran
   after a success, so Italy's prices waited for the next morning, and the
   freshness check failed on 15 Dec. The decision step and the hand-over now
   also run after a failed run (never after a cancelled one). A failed Auction
   wait opens or updates the incident issue.

## Amendment (2026-12-19): a retry loads prices only

From 16 to 19 Dec, ENTSO-E answered many requests with HTTP 599 and 527, so
some zone was nearly always still missing. Point 2 above only skipped a retry
while *nothing* was published; once anything was, the retry ran the full
refresh: every entity, the whole dbt build, the monitor. That made 4 to 6
full refreshes a day. MotherDuck's daily compute limit was reached every day,
and the throttled runs failed.

A retry now loads only the day-ahead prices of the zones just published, and
builds only the two price marts and what they are built from
(`tasks.PRICE_MARTS`). It runs no monitor and no freshness check. Everything
else stays with the scheduled runs, one or two a day.
