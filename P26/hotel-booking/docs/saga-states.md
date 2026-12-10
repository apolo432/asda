# The booking saga: states and compensation

> P17 on the course site is a short brief: "model reserve, bill and notify states with compensation; write the booking change and its outbox record in one local transaction and trace the relay's crash windows; replay through an idempotent consumer and explain the bounded exactly-once-effect claim". The hotel app has had the saga and the outbox since P12c; P17 traces them window by window. Executed (Linux, Python 3.13, PostgreSQL 16, Redis 7).

## saga_runs.state

```mermaid
stateDiagram-v2
    [*] --> room_reserved: hold - reservation Pending + run + key, one hotel transaction
    room_reserved --> charged: card company took the deposit (c-R...)
    room_reserved --> compensated: card declined - room let go, nothing owed
    room_reserved --> compensating: card company did not answer - room let go, refund r-R... owed
    charged --> done: confirm - reservation Confirmed + outbox note, one transaction
    charged --> compensating: room out of service - room let go, refund owed
    compensating --> compensated: refund made (or the unknown charge voided)
    compensating --> stuck: refund refused (card closed) - the in-tray, a person pays
    compensating --> compensating: card company still down - tried again at the next start
    done --> [*]
    compensated --> [*]
    stuck --> [*]
```

## What the guest, the room and the money are in each state

| state | reservation | room held? | money | the guest was told | who moves it on |
|---|---|---|---|---|---|
| room_reserved | Pending | yes | maybe taken (a crash after the charge) | nothing yet | the request; else the next start |
| charged | Pending | yes | taken | nothing yet | the request; else the next start |
| done | Confirmed | yes | taken | 201 | - |
| compensating | Cancelled | no | owed back | 409 RoomWithdrawn or 503 DepositUnconfirmed | the request; else the next start |
| compensated | Cancelled | no | back, or never taken | 402, 409 or 503 | - |
| stuck | Cancelled | no | owed, the card refuses it | 409 RoomWithdrawn | a person, from the in-tray |

## Notify: the note and the email

| Note | Means | Moves on when |
|---|---|---|
| outbox row, sent = false | an email is owed; written in the confirm transaction | the relay publishes it, then marks it |
| outbox row, sent = true; entry in notes | handed to the broker | the email service reads it |
| row in emails | emailed (or about to be: same transaction) | the email service acknowledges the entry |
| entry acknowledged | done | - |
| entry in notes.dead | failed 4 times (P15) | a person fixes the cause and replays |

Compensation is a new action, not a rollback: the room is let go by writing Cancelled, the money by a refund the guest will see on the statement beside the charge. An email already sent cannot be unsent; a booking that was never confirmed never wrote a note, so no email goes out for it.
