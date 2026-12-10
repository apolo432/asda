# Portfolio review sheet (P27)

"Peer review" here means classmates reviewing in class with the criteria below - not academic peer review. Part A is my own rehearsal before the class; Part B is for the classmate who reviews it.

## Part A - self-review rehearsal

| # | Followed | Found at | Finding | Kind | Response | Change made |
|---|---|---|---|---|---|---|
| 1 | Final room: two guests, one room, the same night | portfolio.md (trace table) → interleaving.md → ADR-003 → saga-trace.md → F1 | The rule is traced from requirement to fitness function without a gap | - | none needed | - |
| 2 | Lost reply after a booking | retry-trace.md, ADR-005; crash-windows.md | Clear; the guest's second request gets the first 201 | - | none needed | - |
| 3 | Notification failure | outbox-trace.md, delivery-trace.md, queue-failure-matrix.md | Clear; the one duplicate window W5 is stated | - | none needed | - |
| 4 | S4: a guest sees only her own reservations | quality-scenarios.md S4 says "checked in P21"; threat-model.md says GET is still open (T2) | **Blocker-quality ambiguity**: the scenario reads as met, the threat model says it is not | inconsistency | agreed: S4 is half met | S4 now has a "Status (P27 review)" row saying so, and the roadmap's first item closes it |
| 5 | Occupancy numbers | cqrs-read-model.md, data-product-occupancy.md | Improvement: cancellations are not removed from the projection; the data product's completeness row says so, but the reporting team's consumers might miss it | gap | keep the statement; add BookingCancelled to the roadmap | roadmap item 2 |

## Part B - for the reviewing classmate

| Reviewer | | Date | |
|---|---|---|---|

| # | Scenario or claim followed | Exact artifact and section | Blocker-quality ambiguity | One concrete improvement | Author's response (change or reason) |
|---|---|---|---|---|---|
| 1 | | | | | |
| 2 | | | | | |
| 3 | | | | | |

Questions a reviewer can use: Can I tell what happens when two guests ask for the last room at once? When a reply is lost? When the email cannot be sent? Is each claim marked as executed, test, calculation, source or model? Which limitation is missing?
