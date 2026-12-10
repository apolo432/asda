# Runbook: releasing the manage token without breaking old clients

> P22 on the course site is a short brief: "use supplied old/new request and schema versions; rehearse expand/contract, progressive rollout and compatibility checks; define rollback thresholds, secret/configuration rotation and an audit record; produce a migration runbook and contract-test evidence". Here the change is P21's manage token. Executed (Linux, Python 3.13, PostgreSQL 16, Redis 7); the load balancer is played by the rehearsal script.

The change: DELETE /reservations/{id} and PUT /reservations/{id}/special-request need the Reservation-Token header (ADR-015). Old clients (contract 1.7.0) do not send it. Releasing 2.0.0 at once would break every one of them.

## Versions

| Contract | Server mode | Old client (no token) | New client (token) | File |
|---|---|---|---|---|
| 1.7.0 | before P21 | 204 | - | docs/contracts/history/openapi-1.7.0.yaml |
| 1.8.0 (expand) | HOTEL_TOKEN_MODE=optional | 204, recorded as tokenless | 204 | docs/contracts/history/openapi-1.8.0.yaml |
| 2.0.0 (contract) | HOTEL_TOKEN_MODE=required | 403 NotYourReservation | 204 | docs/openapi.yaml |

Supplied requests: `docs/requests/release/cancel-old-client.http` and `cancel-new-client.http`.

## Steps

| Step | Do | Go on only when | Roll back when | Roll back by |
|---|---|---|---|---|
| 0. Prepare | run `db/migrations/2026-12-10-audit-log.sql` (expand the schema first: a table nothing reads yet) | `\d audit_log` shows the table | - | nothing to undo |
| 1. Expand | release with HOTEL_TOKEN_MODE=optional everywhere: every 201 now carries manageToken; nobody is refused | `python tools/contract_diff.py ...1.7.0.yaml ...1.8.0.yaml` says compatible; tests green | 5xx rate above its usual level | the previous release |
| 2. Wait for clients | tell client teams: send the token | tokenless share below 1% over 7 days: `SELECT avg(tokenless::int) FROM audit_log WHERE at > now() - interval '7 days'` | - | - |
| 3. Canary | one instance with HOTEL_TOKEN_MODE=required; 10% of traffic, then 50% | the canary refused at most 1% of its change requests, over at least 5 requests per step | **more than 1% 403 on the canary** | stop the canary; traffic back to the optional instances |
| 4. Contract | every instance HOTEL_TOKEN_MODE=required; contract 2.0.0 published | an old client gets 403, every new one 204 | 403 rate above 1% for an hour | HOTEL_TOKEN_MODE=optional (a configuration change, no release) |
| 5. Clean up | remove the optional mode from the code a release later | - | - | - |

The rehearsal hit the rollback threshold on purpose: a canary in step 3 while a third of the clients were still old refused 33% of its requests and was stopped. After the clients were upgraded, the same canary refused 0% at 10% and at 50%, and the contract step went through.

## Rotating the token key

| Step | HOTEL_TOKEN_KEYS | Effect |
|---|---|---|
| Today | `k1:<secret 1>` | k1 signs and verifies |
| Rotate | `k2:<secret 2>,k1:<secret 1>` | new bookings get k2 tokens; k1 tokens still work (rehearsed: R211's k1 token cancelled it after the rotation) |
| Watch | - | `SELECT key_id, count(*) FROM audit_log WHERE at > now() - interval '30 days' GROUP BY 1` |
| Retire k1 | `k2:<secret 2>` | only when no stay booked with a k1 token is still ahead - a token lives as long as its booking. Retired too early in the rehearsal: R212's guest got 403 |
| After a leak | `k2:<new>` at once | every k1 token stops working; guests use the front desk; the audit shows which changes were made with k1 since the leak |

The keys come from the environment of each instance, set from the secret store - never from the repository. The value in api_tokens.py (DEV_KEYS) is for the laptop only.

## The audit record

`audit_log`: one row per change or refused attempt - action, reservation id, the key id that signed an accepted token, tokenless (yes/no), the HTTP status, and the mode the instance ran in. Never the token itself, and no personal data. It answers: who still sends no token (step 2), whether the canary refuses (step 3), which keys are still in use (rotation), and who changed a booking (threat T3).

```text
## Step 1 · Expand: 1.8.0 everywhere (HOTEL_TOKEN_MODE=optional); a third of the clients are old

  stable answered: {204: 15}
  audit: optional tokenless=no -> 204: 10; optional tokenless=yes -> 204: 5
  tokenless share 33%: the gate to 'required' stays closed (it opens below 1%)

## Step 2 · A canary with 'required' too early: 50% of the traffic, old clients still a third

  stable answered: {204: 12}; canary answered: {403: 4, 204: 8}
  audit: optional tokenless=no -> 204: 8; optional tokenless=yes -> 204: 4; required tokenless=no -> 204: 8; required tokenless=yes -> 403: 4
  decision: ROLL BACK: 33% of the canary's 12 requests refused (threshold 1%)
  canary stopped; all traffic back on the stable instance (still optional)

## Step 3 · The old clients upgraded (0% old); the canary again, 10% then 50%, then everybody

  canary at 10%: stable {204: 45}, canary {204: 5}; promote: 0% of the canary's 5 requests refused (threshold 1%)
  canary at 50%: stable {204: 10}, canary {204: 10}; promote: 0% of the canary's 10 requests refused (threshold 1%)
  contract: the stable instance restarted with 'required' - 2.0.0 everywhere
  an old client now: 403; audit: required tokenless=yes -> 403: 1

## Step 4 · Rotating the token key: k2 signs, k1 still verifies

  R211 and R212 booked before the rotation, tokens k1.…
  R213 booked after the rotation, token k2.…
  cancel R213 with its k2 token: 204
  cancel R211 with its k1 token: 204
  audit, accepted changes by key: [('k1', 1), ('k2', 1)]
  k1 retired too early: R212's guest still holds a k1 token and gets 403 - k1 may go only when no stay signed with it is still ahead

## The audit record, in all

  mode optional key k1    tokenless no  -> 204: 73
  mode optional key None  tokenless yes -> 204: 9
  mode required key k1    tokenless no  -> 204: 24
  mode required key k2    tokenless no  -> 204: 1
  mode required key None  tokenless no  -> 403: 1
  mode required key None  tokenless yes -> 403: 5
```
