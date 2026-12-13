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
