"""P21: threat T1 - changing somebody else's booking by guessing its id - and its mitigation."""
import unittest

from fastapi.testclient import TestClient

from hotel_booking.api_tokens import TokenKeys
from test_api import MAYA, new_app


class TokenTests(unittest.TestCase):
    def test_a_token_verifies_only_for_its_own_reservation(self) -> None:
        keys = TokenKeys.from_text("k1:one")
        token = keys.issue("R101")
        self.assertEqual("k1", keys.verify("R101", token))
        self.assertIsNone(keys.verify("R102", token))
        self.assertIsNone(keys.verify("R101", token[:-1] + ("A" if token[-1] != "A" else "B")))
        self.assertIsNone(keys.verify("R101", None))

    def test_a_token_signed_with_an_older_key_still_verifies_after_rotation(self) -> None:
        old = TokenKeys.from_text("k1:one").issue("R101")
        rotated = TokenKeys.from_text("k2:two,k1:one")
        self.assertEqual("k1", rotated.verify("R101", old))
        self.assertTrue(rotated.issue("R101").startswith("k2."), "new tokens are signed with the new key")
        self.assertIsNone(TokenKeys.from_text("k2:two").verify("R101", old), "until k1 is retired")


class GuessedIdTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app, self.store = new_app()
        self.client = TestClient(self.app)
        self.token = self.client.post("/reservations", json=MAYA).json()["manageToken"]

    def test_a_stranger_without_the_token_cannot_cancel(self) -> None:
        refused = self.client.delete("/reservations/R101")
        self.assertEqual(403, refused.status_code)
        self.assertEqual("NotYourReservation", refused.json()["title"])
        self.assertEqual("Confirmed", self.store.find("R101").status.value, "Maya still has her room")

    def test_another_reservations_token_does_not_work_either(self) -> None:
        other = TokenKeys.from_environment().issue("R102")
        self.assertEqual(403, self.client.delete("/reservations/R101", headers={"Reservation-Token": other}).status_code)

    def test_a_stranger_cannot_rewrite_the_special_request(self) -> None:
        refused = self.client.put("/reservations/R101/special-request",
                                  json={"specialRequest": "cancel my booking", "basedOn": {}})
        self.assertEqual(403, refused.status_code)

    def test_a_guessed_id_that_does_not_exist_looks_the_same(self) -> None:
        self.assertEqual(self.client.delete("/reservations/R101").json(),
                         self.client.delete("/reservations/R999").json())

    def test_the_guest_with_her_token_can_cancel(self) -> None:
        self.assertEqual(204, self.client.delete("/reservations/R101", headers={"Reservation-Token": self.token}).status_code)


if __name__ == "__main__":
    unittest.main()
