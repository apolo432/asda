"""P23: the request log - one line per request, with a trace id, and nothing personal in it."""
import json
import unittest

from fastapi.testclient import TestClient

from test_api import MAYA, new_app


class RequestLogTests(unittest.TestCase):
    def setUp(self) -> None:
        self.lines: list[str] = []
        self.client = TestClient(new_app(log=self.lines.append)[0])

    def test_the_callers_trace_id_is_kept_and_sent_back(self) -> None:
        answer = self.client.post("/reservations", json=MAYA, headers={"X-Request-Id": "trace-maya-1"})
        record = json.loads(self.lines[-1])
        self.assertEqual("trace-maya-1", answer.headers["X-Request-Id"])
        self.assertEqual({"trace": "trace-maya-1", "method": "POST", "path": "/reservations", "status": 201},
                         {key: record[key] for key in ("trace", "method", "path", "status")})
        self.assertGreaterEqual(record["ms"], 0)

    def test_a_trace_id_is_made_when_the_caller_sends_none(self) -> None:
        answer = self.client.get("/stats")
        self.assertEqual(16, len(answer.headers["X-Request-Id"]))

    def test_no_personal_data_reaches_the_log(self) -> None:
        self.client.post("/reservations", json=MAYA)
        self.assertNotIn("maya", self.lines[-1].lower())


if __name__ == "__main__":
    unittest.main()
