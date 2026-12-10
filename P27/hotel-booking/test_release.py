"""P22: releasing the manage token without breaking old clients - the two token modes, the audit record,
key rotation, and the contract check between versions."""
import unittest
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from hotel_booking.api_tokens import AuditRecord, TokenKeys
from test_api import MAYA, new_app
from tools.contract_diff import compare

HISTORY = Path(__file__).parent / "docs/contracts/history"


def contract(version: str) -> dict:
    return yaml.safe_load((HISTORY / f"openapi-{version}.yaml").read_text(encoding="utf-8"))


class ModeTests(unittest.TestCase):
    def app(self, mode: str, keys: str = "k1:dev-only-not-a-secret"):
        self.audit: list[AuditRecord] = []
        app, self.store = new_app(token_mode=mode, audit=self.audit.append, tokens=TokenKeys.from_text(keys))
        client = TestClient(app)
        token = client.post("/reservations", json=MAYA).json()["manageToken"]
        return client, token

    def test_optional_lets_an_old_client_in_and_records_it(self) -> None:
        client, _ = self.app("optional")
        self.assertEqual(204, client.delete("/reservations/R101").status_code)
        self.assertEqual([AuditRecord("cancel", "R101", None, True, 204)], self.audit)

    def test_optional_still_refuses_a_wrong_token(self) -> None:
        client, _ = self.app("optional")
        answer = client.delete("/reservations/R101", headers={"Reservation-Token": "k1.wrong"})
        self.assertEqual(403, answer.status_code)
        self.assertEqual([AuditRecord("cancel", "R101", None, False, 403)], self.audit)

    def test_required_refuses_an_old_client_and_records_it(self) -> None:
        client, _ = self.app("required")
        self.assertEqual(403, client.delete("/reservations/R101").status_code)
        self.assertEqual([AuditRecord("cancel", "R101", None, True, 403)], self.audit)

    def test_a_new_client_works_in_both_modes_and_the_audit_names_the_key(self) -> None:
        for mode in ("optional", "required"):
            client, token = self.app(mode)
            self.assertEqual(204, client.delete("/reservations/R101", headers={"Reservation-Token": token}).status_code)
            self.assertEqual([AuditRecord("cancel", "R101", "k1", False, 204)], self.audit)

    def test_after_rotation_an_old_token_works_and_new_bookings_get_the_new_key(self) -> None:
        old_token = TokenKeys.from_text("k1:one").issue("R101")
        client, new_token = self.app("required", keys="k2:two,k1:one")
        self.assertTrue(new_token.startswith("k2."))
        self.assertEqual(204, client.delete("/reservations/R101", headers={"Reservation-Token": old_token}).status_code)
        self.assertEqual("k1", self.audit[0].key_id, "the audit shows k1 is still in use")


class ContractTests(unittest.TestCase):
    def test_the_expand_release_breaks_nothing(self) -> None:
        breaking, _ = compare(contract("1.7.0"), contract("1.8.0"))
        self.assertEqual([], breaking)

    def test_the_contract_release_is_breaking_and_says_where(self) -> None:
        breaking, _ = compare(contract("1.8.0"), contract("2.0.0"))
        self.assertEqual(["DELETE /reservations/{id}: header Reservation-Token became required",
                          "PUT /reservations/{id}/special-request: header Reservation-Token became required"], breaking)

    def test_the_current_contract_is_2_0_0(self) -> None:
        current = yaml.safe_load((Path(__file__).parent / "docs/openapi.yaml").read_text(encoding="utf-8"))
        self.assertEqual(contract("2.0.0"), current)


if __name__ == "__main__":
    unittest.main()
