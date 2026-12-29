import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from observability_core import event_payload, emit, configure_events, LOGGER
from monitoring_qa import summarize, percentile95, read_events


class CoreTests(unittest.TestCase):
    def test_strict_event_schema(self):
        data=event_payload("request",request_id="a"*32,endpoint="views.public_jobs",method="GET",status=200,duration_ms=4.123)
        self.assertEqual(data["duration_ms"],4.12)
        self.assertEqual(data["endpoint"],"views.public_jobs")
        self.assertNotIn("path",data)
        with self.assertRaises(TypeError):
            event_payload("request", password="never")
        self.assertEqual(event_payload("request",endpoint="/reset_password/private")["endpoint"],"unmatched")
        self.assertEqual(event_payload("request",request_id="untrusted")["request_id"],"unavailable")
        self.assertEqual(event_payload("request",method="weird")["method"],"OTHER")

    def test_rotating_json_and_summary(self):
        with tempfile.TemporaryDirectory() as temp:
            target=Path(temp)/"events.jsonl"
            # Avoid reconfiguring shared handler state for other tests.
            saved=LOGGER.handlers[:]
            from logging import NullHandler
            LOGGER.handlers=[NullHandler()]
            try:
                configure_events(target)
                emit("request",request_id="f"*32,endpoint="health_live",method="GET",status=200,duration_ms=10)
                emit("handled_failure",request_id="f"*32,endpoint="health_live",method="GET")
                emit("request",request_id="e"*32,endpoint="health_ready",method="GET",status=503,duration_ms=100)
                rows=list(read_events(target))
                self.assertEqual(summarize(rows)["5xx"],1)
                self.assertEqual(summarize(rows)["handled_failures"],1)
                self.assertEqual(summarize(rows)["p95_ms"],100)
            finally:
                for handler in LOGGER.handlers: handler.close()
                LOGGER.handlers=saved
        self.assertIsNone(percentile95([]))

    def test_refuses_log_inside_repo(self):
        with self.assertRaises(ValueError):
            configure_events(Path(__file__).resolve().parent/"private.jsonl")

    def test_local_probe_correlation_and_redaction(self):
        from monitoring_qa import run
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"events.jsonl"
            events=[]
            endpoints=["health_live","health_ready","unmatched","unmatched","auth.logout"]
            statuses=[200,200,404,405,403]
            def fake_probe(port,route,method,data):
                index=len(events)
                rid=f"{index:032x}"
                status=statuses[index]
                events.append({"event":"request","request_id":rid,"endpoint":endpoints[index],
                               "method":method,"status":status,"duration_ms":1})
                path.write_text("\n".join(json.dumps(e) for e in events)+"\n",encoding="utf-8")
                return status,{"x-request-id":rid,"allow":"POST"},rid.encode()
            with patch("monitoring_qa.probe",side_effect=fake_probe):
                self.assertTrue(run(5008,path))
