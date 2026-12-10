"""Stays (P20): what happens at the front desk once a guest arrives - check-in, room moves, check-out.

Event-sourced: the state of a stay is never stored, only the events that made it, in one stream per
reservation (stay-R101). Each append names the version it was decided from, so two desks acting on the
same stay at once cannot both win."""
