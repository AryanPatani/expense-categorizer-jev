# Cost protection design (Week 4, sub-step A1)

Status: DRAFT for owner approval. No code is written under this design yet.

Evidence used (nothing invented): 660 input tokens per call measured over 105
calls (69,344 total); recording run of 87 calls reporting 57,596 input tokens;
price $0.042 per 1M input tokens for `jev-1.13.0` (NOT CONFIRMED on the live
page; a copy dated 28 Oct 2026 showed this price); the $0.021 offer covers only
`jev-1.16.0`, so the standard rate is assumed. Output tokens are free at the
time of writing. Balance, auto-recharge, separate deployment key, usage alerts:
all NOT CONFIRMED. Unconfirmed items block deployment and live calls, not
offline building.

## 1. Cost arithmetic

Formula: `cost per call = tokens per call x price per token`.

- Tokens per call: 660 (measured). The recording averaged 57,596 / 87 = 662,
  which supports the assumption.
- Price per token: $0.042 / 1,000,000 = $0.000000042.
- Raw cost per call: 660 x $0.000000042 = $0.00002772.
- Safety margin: 1.5x, so the planning cost is $0.00004158 per call.
- Hard cap $1.00: floor(1.00 / 0.00004158) = 24,049 calls. Recommended limit:
  **24,000 total calls** (round, with extra slack).
- Daily cap (one tenth): **2,400 calls per UTC day**.

Worst-case tokens for one call: the v2 definitions total roughly 1,200
characters (~300 tokens), instructions are small, and a note can be 200
characters (~50 tokens for plain text, up to ~200 for dense scripts). Observed
framing overhead is large (660 average with short notes), so a rough worst
case is ~900 tokens. The 1.5x margin (990 tokens of budget) covers it, but
this is a rough bound because the exact tokenizer is unknown.

Reconciliation: log `usage.input_tokens` from every live call. Alert if the
daily average exceeds 800 (1.2x the assumption) or any single call exceeds
1,500. Also log output tokens; they are free now, but re-check the pricing
page before every deployment in case that changes.

Q: Why a 1.5x margin instead of trusting 660? A: 660 is an average over short
notes, and one long note can cost nearly double. The margin turns surprise
tokens into planned spend.
Q: Why cap calls instead of dollars directly? A: The model bills after the
fact, but the gate must decide before calling. Call limits with a margined
unit cost are the enforceable form of a dollar cap.

## 2. Request flow

```mermaid
flowchart TD
    A[Request in] --> B{Note length and size OK?}
    B -- No --> R422[422 invalid input]
    B -- Yes --> C{Rate limit OK?}
    C -- No --> R429[429 slow down]
    C -- Yes --> D{Valid live key header?}
    D -- Absent --> DEMO[Demo mode]
    D -- Wrong --> R401[401 bad key]
    D -- Valid --> E{In cache?}
    E -- Hit --> HIT[Return cached answer, mode cache]
    E -- Miss --> F{Budget left?}
    F -- No --> DEMO2[Demo mode + live budget is used up notice]
    F -- Yes --> G[Reserve one call]
    G --> H[Call Jev]
    H --> I[Store in cache, respond mode live]
```

In words: cheap checks run first so junk never touches money. A missing key
gets demo mode, but a wrong key gets 401 (a keyed request must never silently
downgrade, or key bugs hide). Cache hits answer free. Budget misses fall back
to demo with a plain notice, never an error, so the site keeps working.
Every response names its `mode` (`demo`, `cache`, or `live`) and carries a
`live_available` flag. Stored-expense and report endpoints always need the API
key. Demo requests are stateless: nothing is written.

Q: Why is a wrong key 401 but a missing key demo? A: A missing key is a guest
using the demo. A wrong key is a broken integration that must shout, not
whisper.
Q: Why fall back to demo instead of erroring when the budget ends? A: Errors
punish visitors for the owner's empty wallet. Demo keeps the site useful while
saying plainly that live mode is spent.

## 3. Budget storage in PostgreSQL

Tables (new migration):

- `live_budget_total`: one row. Columns: `id` (always 1), `used`, `cap`,
  `alert80_sent`, `updated_at`.
- `live_budget_daily`: one row per day. Columns: `day` (DATE, UTC),
  `used`, `cap`, `alert80_sent`.

Atomic reservation in ONE transaction: lock the total row and today's daily
row with `SELECT ... FOR UPDATE` (inserting today's row if missing), check
`used < cap` on both, increment both, set `alert80_sent` when crossing 80%,
commit. Either both counters move or neither does, so floods cannot overspend.
Row locks serialize reservations; at this traffic the wait is invisible.

Day boundary is UTC, computed as `(now() AT TIME ZONE 'UTC')::date` in SQL,
never the server clock. Rollover needs no job: the first request of a new day
inserts a fresh row.

If the Jev call fails AFTER the reservation, the count is NOT refunded. The
conservative reason: a failed call may still have been billed, and we cannot
prove otherwise, so the budget must assume the worst. Live calls use
`RetryPolicy(max_retries=0)`, so one reservation is at most one request.

Restarts and redeploys keep counters because they live in Postgres, not in
process memory. An admin raises or resets the cap with an authenticated
endpoint (or direct SQL in an emergency); every change is logged with who and
when. The 80% alert fires once because the flag flips inside the same
reservation transaction.

Q: Why `SELECT ... FOR UPDATE` instead of two quick updates? A: Two separate
updates let concurrent requests slip between the check and the write. The lock
makes check-plus-write one indivisible act.
Q: Why no refund on failure? A: Refunds assume the failure was free, which we
cannot verify. An un-refunded failure costs at most one budgeted call, while a
wrong refund can drain real money.

## 4. Cache

Key: HMAC-SHA256 over (normalized note, amount, model, definitions version),
using a server-side key from the environment. All four parts matter: the note
and amount define the question, while the model and definitions versions
define who answers it. Without the versions, an old answer could pose as a new
model's. Cache hits use no budget.

For privacy the cache stores ONLY the hash plus the result, never the note
text. What we lose: operators cannot browse what is cached, debug entries by
eye, or clean one note on request. That is the price of the guarantee.

Expiry: rows carry `cached_at`, reads ignore rows older than 90 days, and a
small cleanup deletes them. No hard row cap at this scale; revisit if the
table passes 50,000 rows.

Q: Why hash instead of storing the note? A: A hash cannot be read back into
someone's transaction text. Stolen cache rows stay meaningless.
Q: Why do model and definitions versions join the key? A: Same note plus new
wording can give a new answer. The versions keep each generation of answers
in its own lane.

## 5. Demo mode

Demo answers come only from the 87 recorded synthetic notes. For a note that
is NOT recorded, the options are:

- Option A (APPROVED): HTTP 200, `mode: demo`, no category, a plain message
  ("This note is not in the demo set"), plus at most 10 sample notes to try.
  Nothing is stored.
- Option B (rejected): a keyword fallback clearly labeled as a low-trust demo guess.
- Option C (rejected): HTTP 404 with the same message as A.

Trade-offs: A never lies and teaches the visitor, at the cost of no answer
for new notes. B always answers but its guesses can look authoritative and
embarrass the project. C is honest but feels broken to click.

Plumbing (A3): the public demo lives at `/demo/*` (stateless, keyless). The
stored categorize endpoints (`POST /expenses`, `POST /expenses/batch`) will
require the API key once auth lands (401 without it). Demo batch max 40 rows.

Q: Why not let demo call the live model for unknown notes? A: That is an open
wallet. Demo must be provably free under every input.
Q: Why show sample notes instead of just an error? A: Visitors arrive curious,
not trained. Samples turn a dead end into a tour.

## 6. Authentication and admin

- Live key header: `X-API-Key`. Admin key header: `X-Admin-Key`. Both values
  live in environment variables, never in the repo, the image, or the logs.
- Comparison uses `hmac.compare_digest` so timing leaks nothing.
- On categorize endpoints: no key means demo mode, invalid key means 401.
  On admin endpoints: no key means 401, live key means 403 (known key, wrong
  room). Stored-expense and report endpoints need the API key. Demo requests
  are stateless. The keys are separate values so a leaked live key cannot
  touch admin functions.
- Rotation without downtime: the server accepts two live keys (primary and
  secondary). Add the new key as secondary, deploy, switch callers, then
  remove the old one. Nobody restarts anything mid-traffic.

Q: Why two different keys instead of one? A: Separation of blast radius. A
leaked demo key cannot raise budgets or read counters.
Q: Why `compare_digest` for a simple string match? A: Plain `==` quits at the
first wrong letter, and timing reveals how many letters matched. Constant-time
comparison leaks nothing.

## 7. Rate limits and size limits

Suggested: demo 60 requests per minute per IP; live 10 per minute per key plus
a per-IP backstop; batch at most 40 rows in demo and 10 in live; note length
stays at 200 everywhere. Library: slowapi or equivalent middleware.

Client IP behind a proxy comes from `X-Forwarded-For`, but any client can
forge that header if the platform does not strip it. So: trust only the
rightmost address your provider documents as its own, and keep per-key and
global limits as the real guard. Check in the hosting docs: how the client IP
is passed, whether the platform strips spoofed headers, and which header (if
any) is safe.

Implementation notes (A5): the limiter is in-memory (`ratelimit.py`), so
limits reset on restart and are per instance, not shared. It keys on
`request.client.host` and never trusts `X-Forwarded-For` yet, which means
behind a proxy that does not set distinct client addresses, all users may
share one IP and one allowance. Failed auth locks the IP (429) after
`rate_authfail_per_min` failures until the window passes.

Q: Why different limits for demo and live? A: Demo costs nothing, so it can be
generous. Live costs money per call, so its limits are part of the wallet.
Q: Why not trust `X-Forwarded-For` blindly? A: It is client ink on the
envelope. Without the platform rewriting it, an attacker writes any address
and walks past per-IP limits.

## 8. Public status

`GET /status` returns only `{ "live_available": true | false }`. No dollar
amounts, no counters, no key hints, no budget percentages. Attackers learn
nothing plannable; visitors learn whether live answers exist right now.

Q: Why hide the remaining budget? A: A visible counter tells an attacker
exactly how much free money sits in the jar and when to strike.
Q: Why a boolean instead of three states? A: Visitors need one answer: will my
note go live or to demo. Extra states leak internals without helping anyone.

## 9. CORS

`allow_origins` comes from an environment variable listing only the owner's
domains. CORS tells browsers which sites may read responses across origins.
What it does: stops random websites from calling the API through a visitor's
browser. What it does NOT do: stop curl, scripts, or apps, which ignore CORS
entirely. CORS is politeness between browsers, never authentication.

Q: Why read origins from the environment? A: Domains differ between local,
preview, and production. Code must not change to move house.
Q: If curl ignores CORS, why bother? A: Because browsers obey it, and most
drive-by abuse rides a victim's browser. It closes the easy door, not every
door.

## 10. Secrets and logging

What could leak, and the rule for each: request headers (log key presence as
true/false, never the value); exception messages (log our safe wrapper text
only); the Jev SDK error text (log the exception type, never its text, since
it may echo keys, URLs, or request bodies); the recording script output (never
print the key; the design already avoids it).

History scan before every release, with gitleaks:

```powershell
gitleaks detect --source . -v
```

If a key leaked: rotate it immediately (add new, deploy, revoke old), check
logs and history for copies, and treat the old key as public from that moment.
Plan: use a SEPARATE deployment Jev key from the dev key. Check with TypeSafe
whether multiple keys are allowed; if not, the single key rotates on any
suspicion, and the deployment value is the one that lives longest.

Q: Why log the exception type but not its text? A: The type (`Timeout`,
`AuthError`) diagnoses fine. The text may carry the very secret that failed.
Q: Why scan history and not just current files? A: Deleting a committed key
leaves it in every clone forever. Only a history scan sees the buried copy.

## 11. Test plan (names only; written in A3)

- `test_live_requires_key`: no key on a keyed live call gives 401; demo still works.
- `test_rate_limit_returns_429`: hammering past the limit gives 429, then recovers.
- `test_guard_falls_back_at_daily_cap`: the 2,401st call of the day gets demo mode.
- `test_guard_falls_back_at_total_cap`: the 24,001st call gets demo mode.
- `test_counters_survive_restart`: counters live in Postgres, verified across instances.
- `test_concurrent_reservations_capped`: 50 parallel fake calls never exceed the cap.
- `test_cache_hit_skips_live_call`: second identical note costs zero budget.
- `test_unrecorded_demo_note`: behaves exactly as the approved demo option.
- `test_admin_needs_admin_key`: live key on admin routes gives 403; missing gives 401.

All money tests use the fake categorizer. The real model is never called by tests.

Q: Why test with the fake instead of mocking Jev? A: The fake exercises the
real pipeline, cache keys, and counters end to end. A mock would only test the
test.
Q: Why a concurrency test at all? A: Budget bugs hide in timing. Fifty voices
shouting at once is the only way to prove the lock holds.

## 12. Open questions and hosting checks

Open questions for the owner: approve the 24,000 / 2,400 call limits; choose
demo option A, B, or C; approve no-refund on failed calls; approve the 90-day
cache TTL; confirm the price read date; answer the balance, auto-recharge,
deployment-key, and alert questions left blank above.

Must check in the hosting provider's CURRENT docs: free database size limits
and expiry; sleeping or cold-start behavior and what wakes the app; how the
client IP is passed and whether spoofed proxy headers are stripped; how
environment variables are set and rotated; region and data residency; log
retention and who can read logs.

Q: Why list docs to check instead of just picking settings? A: Platforms
change faster than designs. A setting copied from memory can be wrong on
arrival day.
Q: Why is sleeping behavior a cost question? A: A sleeping app that wakes per
visitor can surprise you with wake-up calls and cold migrations. Know the
alarm clock before trusting it.

## Decisions (approved by owner)

1. APPROVED: call limits 24,000 total and 2,400 per UTC day.
2. APPROVED option A: HTTP 200, message plus at most 10 samples, nothing stored.
3. APPROVED: no refund on failure, with `RetryPolicy(max_retries=0)` so one
   reservation is at most one request.
4. APPROVED: HMAC-SHA256 cache key, hash plus result only, 90-day TTL.
   Cache hits use no budget.
5. APPROVED: categorize endpoints (no key = demo, invalid key = 401), admin
   endpoints (no key = 401, live key = 403), stored-expense and report
   endpoints need the API key, demo stateless.
6. APPROVED as starting values: 60/min demo, 10/min live, smaller live batches.
7. APPROVED: public status shows only `live_available`. `/health` returns only
   `status`; the CI fake-mode check and the tests change in the same build.
8. Price $0.042/1M for `jev-1.13.0`, NOT CONFIRMED on the live page (copy dated
   28 Oct 2026). Balance, auto-recharge, deployment key, usage alerts: NOT
   CONFIRMED. These block deployment and live calls, not offline building.

## 13. Batch half-spend (FIXED in A6)

`POST /expenses/batch` in jev mode now validates every row first, then
reserves all valid rows in ONE atomic `UPDATE` (`reserve_many`). Short on
budget: 503 with zero calls, zero slots used, nothing stored. Invalid rows
use no budget and are still reported. Prepaid rows skip per-call reservation
via a request-scoped, thread-local prepaid counter; a mid-batch model failure
keeps the reservation (no refunds). Locked in by `test_batch_all_or_nothing`
plus the exact-fit, one-short, daily-cap, invalid-rows, and concurrent-batch
tests.

Still half-spends: the `app.py` CSV upload. Each row reserves on its own, so
a denial stops the file with earlier billed rows shown. It is UI-only and
user-driven (and never stores anything), so the fix is deferred; if it ever
matters, the fix is the same reserve-first pattern.

