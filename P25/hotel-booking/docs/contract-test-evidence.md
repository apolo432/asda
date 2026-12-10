# Contract-test evidence

> P22 on the course site is a short brief: "use supplied old/new request and schema versions; rehearse expand/contract, progressive rollout and compatibility checks; define rollback thresholds, secret/configuration rotation and an audit record; produce a migration runbook and contract-test evidence". Here the change is P21's manage token. Executed (Linux, Python 3.13, PostgreSQL 16, Redis 7); the load balancer is played by the rehearsal script.

## The schema versions compared (`tools/contract_diff.py`)

```text
1.7.0 -> 1.8.0: compatible
  compatible: DELETE /reservations/{id}: header Reservation-Token added as optional
  compatible: DELETE /reservations/{id}: new answer 403 (a client must treat an unknown status by its class)
  compatible: POST /reservations: response field manageToken added
  compatible: PUT /reservations/{id}/special-request: header Reservation-Token added as optional
  compatible: PUT /reservations/{id}/special-request: new answer 403 (a client must treat an unknown status by its class)
1.8.0 -> 2.0.0: BREAKING
  breaking:   DELETE /reservations/{id}: header Reservation-Token became required
  breaking:   PUT /reservations/{id}/special-request: header Reservation-Token became required
1.7.0 -> 2.0.0: BREAKING
  breaking:   DELETE /reservations/{id}: header Reservation-Token added as required
  breaking:   PUT /reservations/{id}/special-request: header Reservation-Token added as required
  compatible: DELETE /reservations/{id}: new answer 403 (a client must treat an unknown status by its class)
  compatible: POST /reservations: response field manageToken added
  compatible: PUT /reservations/{id}/special-request: new answer 403 (a client must treat an unknown status by its class)
```

1.7.0 to 1.8.0 adds only what an old client may ignore: the release is safe. 1.8.0 to 2.0.0 makes the header required: it is breaking, and may only be released after the tokenless share is below 1% (docs/migration-runbook.md).

## The tests (`test_release.py`, `test_tokens.py`, `test_contract.py`)

| Test | Old client | New client | Shows |
|---|---|---|---|
| optional lets an old client in and records it | 204, audit tokenless | - | expand step keeps 1.7.0 clients working |
| optional still refuses a wrong token | - | 403 | expand is not a hole: only a missing token is let through |
| required refuses an old client and records it | 403, audit tokenless | - | the contract step, and what the canary measures |
| a new client works in both modes, the audit names the key | - | 204 in both | 1.8.0 clients survive the contract step |
| after rotation an old token works, new bookings get k2 | - | 204 with k1 | rotation needs no client change |
| the expand release breaks nothing | - | - | contract_diff 1.7.0 to 1.8.0: no breaking change |
| the contract release is breaking and says where | - | - | contract_diff 1.8.0 to 2.0.0: two required headers |
| the current contract is 2.0.0 | - | - | docs/openapi.yaml matches the history |
| BookingConfirmed 1.0 and 1.1 (P19) | - | - | the message contract, checked the same way |

All 92 tests pass; `lint-imports`: Contracts: 3 kept, 0 broken.
