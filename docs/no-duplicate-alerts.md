# How two workers avoid sending the same alert twice

Two workers run at once so that losing one does not leave the sites unwatched. That
creates three chances to send a duplicate. Each is closed in a different place.

**In short:** Redis stops workers doing the same work twice. Postgres makes sure that
if they do anyway, it does not matter.

## 1. Both workers check the same site

Due sites sit in a Redis sorted set, scored by due time. A worker claims some with a
Lua script, which Redis runs as one uninterrupted step: read what is due, then push
each score 90 seconds ahead. A second worker asking a moment later no longer sees them.

If the worker dies, nobody has to clean up. After 90 seconds the site is due again.
The lease is longer than the longest allowed check (60 seconds).

This saves work, but is not trusted for correctness. Redis can be wiped, and a worker
can freeze past its lease.

Code: `jaagte/queue.py`

## 2. Both workers record the same failure

Suppose they do overlap, and both see one failed request. Counted twice, a two-failure
blip could pass for three failures and raise a false alarm.

Every site row has a number, `seq`. A worker reads it before the check, and saves the
result only if it has not changed:

1. Lock the site row (`SELECT ... FOR UPDATE`).
2. If `seq` has moved, throw the result away.
3. Otherwise save the result, add 1 to `seq`, and decide: blip or outage?

The second worker waits at step 1, then finds a new number at step 2. No clocks are
compared, so it does not matter if the machines disagree about the time.

If the decision is "outage", the incident **and its alert rows** are written in that
same transaction. There is never an outage without its alert, or an alert without its
outage. Two database rules stand behind the code:

- one open incident per site (partial unique index `one_open_incident`)
- one alert per incident, kind and channel (unique constraint on `alerts`)

Code: `jaagte/store.py`, `jaagte/migrations/001_init.sql`

## 3. Both workers send the same alert

Alerts wait in a table and any worker may send them. A worker claims one row with
`FOR UPDATE SKIP LOCKED` and marks it `sending` for 60 seconds. Other workers skip rows
that are locked or already claimed. Sending is cut off after 20 seconds, well inside
the claim.

"Back up" also waits until the "down" alert for that outage is sent or given up on, so
they cannot arrive in the wrong order.

Code: `jaagte/alerts.py`

## What is not guaranteed

Two healthy workers do not send duplicates. A failure at exactly the wrong moment can
still cause one:

- Telegram accepts the message, then the worker dies before writing `sent`.
- Telegram accepts the message, but its reply is lost, so it looks like a failure.
- A worker freezes between claiming and sending for longer than its claim.

From our side, "sent, but not confirmed" looks the same as "not sent". The choice is to
try again and risk a second message, or stop and risk silence. A watchman should not
risk silence, so it tries again. Emails carry the same `Message-ID` on every attempt, so
a mail system that removes duplicates by ID can do so. Telegram has no equivalent.

## How it is tested

| Claim | Test |
|---|---|
| Workers never hold the same site | `test_two_workers_never_hold_the_same_site` |
| 20 workers recording one failure count it once | `test_overlapping_checks_count_once` |
| 8 senders, 10 alerts, 10 messages | `test_many_dispatchers_send_each_alert_once` |
| A dead sender's alert still goes out | `test_alert_claimed_by_a_dead_worker_is_sent_after_its_lease` |
| Two real processes: a blip, then an outage, then recovery | `test_two_workers_one_alert_each_way` |
| One worker killed and Redis wiped mid-outage | `test_outage_is_still_reported_when_a_worker_is_killed_and_redis_is_wiped` |
