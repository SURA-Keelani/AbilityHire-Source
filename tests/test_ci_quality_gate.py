import unittest

from ci_quality_gate import audit_inventory, bandit_gate, unexpected_skips


class GateTests(unittest.TestCase):
    def test_bandit_policy(self):
        report={"errors":[],"results":[{"issue_severity":"MEDIUM","test_id":"B608"}],"metrics":{"_totals":{"loc":100}}}
        self.assertTrue(bandit_gate(report))
        report["results"].append({"issue_severity":"HIGH"})
        self.assertFalse(bandit_gate(report))
        report["results"]=[]
        report["errors"]=[{"filename":"broken.py"}]
        self.assertFalse(bandit_gate(report))

    def test_missing_scan_fails_closed(self):
        for report in ({}, {"errors":[],"results":[],"metrics":{"_totals":{"loc":0}}}):
            with self.assertRaises(ValueError):
                bandit_gate(report)

    def test_only_explicit_skip_allowed(self):
        class Fake:
            def __init__(self,name): self.name=name
            def id(self): return self.name
        allowed=Fake("test_vector_matching.VectorMatchingTests.test_real_chroma_ephemeral_retrieval")
        other=Fake("test_other.A.test_skipped")
        self.assertEqual(unexpected_skips([(allowed,"held"),(other,"missing dependency")]),[other.id()])

    def test_audit_inventory_maps_only_cpu_torch(self):
        self.assertEqual(audit_inventory([("torch", "2.16.0+cpu"), ("PyYAML", "6.0.3"),
                                          ("pip-audit", "2.10.1")]),
                         "pip-audit==2.10.1\npyyaml==6.0.3\ntorch==2.16.0\n")

    def test_audit_inventory_fails_closed(self):
        for installed in ([], [("pip", "26.3")], [("torch", "invalid")],
                          [("torch", "2.16.0+cu130")],
                          [("torch", "2.16.0+cpu"), ("other", "1.0+custom")],
                          [("torch", "2.16.0+cpu"), ("Torch", "2.16.0")],
                          [("torch", "2.16.0+cpu"), ("bad name", "1.0")]):
            with self.subTest(installed=installed), self.assertRaises(ValueError):
                audit_inventory(installed)
