# Hotel contexts

## Words

| Word | Meaning here | Name in our code |
|---|---|---|
| Stay | Check-in to check-out, half-open: 12–14 Nov = the nights of the 12th and 13th | DateRange |
| Reservation | Guest + room + stay + status, with an id such as R101 | Reservation |
| Confirmed | The room is promised to this guest for these nights | ReservationStatus.CONFIRMED |
| Guest | The person who books and stays, with a name and an email: Maya, maya@example.com | Guest |
| Room | One room the hotel sells, with a number and a type: R7 | Room |
| Room type | The kind of room: Standard or Deluxe | Room.type |
| Nightly price | What one night in the room costs; Deluxe costs more than Standard | not in code yet |
| Out of service | The room is not on sale for a while, for example during repairs | not in code yet |
| Cancelled | The promise is withdrawn; the nights are free again | ReservationStatus.CANCELLED |
| Book | Ask for a room for a stay; the answer is Accepted with an id, Unavailable or InvalidDates | BookingService.reserve |
| Cancel | Withdraw a reservation by its id: cancelling R101 frees R7 for 12–14 Nov | BookingService.cancel |
| Free rooms | The rooms with no Confirmed reservation that shares a night with the stay | BookingService.find_free_rooms |
| Deposit | 30% of the stay's price, taken when the guest books | not in code yet |
| Paid | The deposit was taken | not in code yet |
| Declined | The deposit could not be taken | not in code yet |
| Confirmation message | The email or SMS that tells the guest the booking is confirmed | NotificationSender.send_confirmation |
| Sent | The message reached the provider | not in code yet |
| Failed | The message could not be sent; the booking stays Confirmed (R6) | not in code yet |

## Rooms

Job: knows which rooms the hotel sells.

| Word | Meaning here |
|---|---|
| Room | One room the hotel sells, with a number and a type: R7 |
| Room type | The kind of room: Standard or Deluxe |
| Nightly price | What one night in the room costs; Deluxe costs more than Standard |
| Out of service | The room is not on sale for a while, for example during repairs |

Rules this context owns:
- A room that is out of service is not offered to guests.
- The nightly price depends on the room type.

Needs from other contexts: nothing.
Tells other contexts: nothing. It answers Reservations' question "which rooms exist?".

## Reservations

Job: decides whether a guest gets a room for some nights, and keeps every reservation.

| Word | Meaning here |
|---|---|
| Stay | Check-in to check-out, half-open: 12–14 Nov = the nights of the 12th and 13th |
| Reservation | Guest + room number + stay + status, with an id such as R101 |
| Confirmed | The room is promised to this guest for these nights |
| Cancelled | The promise is withdrawn; the nights are free again |
| Guest | The person who books and stays, with a name and an email |
| Book | Ask for a room for a stay; the answer is Accepted with an id, Unavailable or InvalidDates |
| Cancel | Withdraw a reservation by its id |
| Free rooms | The rooms with no Confirmed reservation that shares a night with the stay |

Rules this context owns:
- A room never has two Confirmed reservations that share a night.
- Check-out must be after check-in.
- Cancelling a reservation frees its nights for new bookings.

Needs from other contexts: the list of rooms (Rooms); from P17, a taken deposit (Payments).
Tells other contexts: ReservationConfirmed (Notifications).

## Payments

Job: takes deposits and records whether they were paid.

| Word | Meaning here |
|---|---|
| Deposit | 30% of the stay's price, taken when the guest books |
| Paid | The deposit was taken |
| Declined | The deposit could not be taken |

Rules this context owns:
- The deposit is 30% of the stay's price.
- Only a Paid deposit can be refunded.

Needs from other contexts: the nightly price (Rooms), to check the 30% deposit. This arrives with deposits in P17.
Tells other contexts: nothing. It answers Reservations' request "take a deposit" with Paid or Declined.

## Notifications

Job: tells guests what happened, by email or SMS.

| Word | Meaning here |
|---|---|
| Confirmation message | The email or SMS that tells the guest the booking is confirmed |
| Sent | The message reached the provider |
| Failed | The message could not be sent; the booking stays Confirmed (R6) |

Rules this context owns:
- A failed message is recorded as Failed and never changes the reservation.

Needs from other contexts: nothing. It receives the ReservationConfirmed event.
Tells other contexts: nothing.

## Same word, different meaning

| Word | Rooms | Reservations | Payments | Notifications |
|---|---|---|---|---|
| Room | R8 as a product: Deluxe, its nightly price, in or out of service | Only the number R8 on a reservation | Not used | Text in the message: "Room R8" |
| Status | In service / out of service | Confirmed / Cancelled | Paid / Declined | Sent / Failed |
| Cancel | Take a room off sale | Withdraw a reservation | Refund a deposit | Not used |

If Notifications could change a reservation's status to Failed, a failed SMS would turn Maya's R101 from Confirmed into Failed: Maya would lose R7 because of a message, and rule R6 would be broken.

## Rule owners

| Card | Rule | Owner | Why this owner |
|---|---|---|---|
| 1 | A room never has two Confirmed reservations that share a night. | Reservations | It keeps every reservation of the room, so it can check them all together. |
| 2 | Check-out must be after check-in. | Reservations | The stay is its word, and it refuses wrong dates before anything else. |
| 3 | Cancelling a reservation frees its nights for new bookings. | Reservations | It keeps the status, and only Confirmed reservations block a room. |
| 4 | A room that is out of service is not offered to guests. | Rooms | It knows which rooms are on sale. |
| 5 | The nightly price depends on the room type (Deluxe costs more than Standard). | Rooms | It keeps each room's type and price. |
| 6 | The deposit is 30% of the stay's price. | Payments | Money rules belong to Payments; it asks Rooms for the nightly price. |
| 7 | Only a Paid deposit can be refunded. | Payments | It keeps the payment status. |
| 8 | A failed message is recorded as Failed and never changes the reservation. | Notifications | It keeps the message status, and R6 forbids it to touch the reservation. |

## Between contexts

### Reservations → Notifications: ReservationConfirmed (event)

Sent when: a reservation is saved as Confirmed.

Fields:
- reservationId: R101
- guestEmail: maya@example.com
- roomNumber: R7
- checkIn: 2026-11-12
- checkOut: 2026-11-14

Reservations does not wait for an answer. A failed message never changes R101 (rule R6).

Never crosses: Reservations' list of reservations. Notifications never reads it.

### Reservations → Rooms: which rooms exist? (question)

Sent when: Reservations lists free rooms or checks a booking request.

What Reservations sends: only the question; no reservation data.

The answer and its fields: the rooms on sale, each with:
- number: R7
- type: Standard

Rooms that are out of service are left out of the answer (card 4).

Never crosses: reservations and guests. Rooms never learns who booked which room.

### Reservations → Payments: take a deposit (question, from P17)

Sent when: a booking needs its deposit, before it is confirmed (from P17).

What Reservations sends:
- reservationId: R101
- amount: the deposit to take

The answer and its fields:
- status: Paid or Declined

Never crosses: the guest's card details never reach Reservations, and Reservations' list of reservations never reaches Payments.
