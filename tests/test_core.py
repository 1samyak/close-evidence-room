import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from close_evidence_room import evaluate

FIXTURE = json.loads((Path(__file__).parents[1]/"examples"/"fictional-close.json").read_text())


class CloseTests(unittest.TestCase):
    def setUp(self):
        self.s = copy.deepcopy(FIXTURE)

    def states(self):
        return [x["status"] for x in evaluate(self.s)["controls"]]

    def test_ready(self):
        r = evaluate(self.s)
        self.assertTrue(r["all_controls_approved_preview"])
        self.assertFalse(r["close_authorized"])
        self.assertEqual(self.states(), ["approved_preview"]*2)

    def test_missing_evidence(self):
        self.s["evidence"].pop(0)
        self.assertEqual(self.states(), ["blocked", "blocked"])

    def test_tamper(self):
        self.s["evidence"][0]["content"] += "!"
        r = evaluate(self.s)
        self.assertEqual(r["controls"][0]["tampered_evidence"], ["bank"])
        self.assertEqual(self.states(), ["blocked", "blocked"])

    def test_rehash_still_stale(self):
        e = self.s["evidence"][0]
        e["content"] += "!"
        e["sha256"] = hashlib.sha256(e["content"].encode()).hexdigest()
        self.assertEqual(self.states(), ["stale_approval", "blocked"])
        self.s["approvals"][0]["binding_sha256"] = evaluate(self.s)["controls"][0]["binding_sha256"]
        self.assertEqual(self.states(), ["approved_preview", "stale_approval"])

    def test_reviewer_change(self):
        self.s["actors"].append({"id":"other","role":"reviewer"})
        self.s["approvals"][0]["reviewer"] = "other"
        self.assertEqual(self.states(), ["approved_preview", "stale_approval"])

    def test_self_approval(self):
        self.s["approvals"][0]["reviewer"] = "maker"
        self.assertEqual(self.states(), ["invalid_reviewer", "blocked"])

    def test_unknown_reviewer(self):
        self.s["approvals"][0]["reviewer"] = "unknown"
        self.assertEqual(self.states(), ["invalid_reviewer", "blocked"])

    def test_missing_approval(self):
        self.s["approvals"].pop(0)
        self.assertEqual(self.states(), ["awaiting_review", "blocked"])

    def test_period_change(self):
        self.s["period"]["start"] = "2026-11-01"
        self.assertEqual(self.states(), ["stale_approval", "blocked"])

    def test_version_change(self):
        self.s["plan_version"] = "v2"
        self.assertEqual(self.states(), ["stale_approval", "blocked"])

    def test_cyclic(self):
        self.s["tasks"][0]["dependencies"] = ["close-check"]
        with self.assertRaises(ValueError): evaluate(self.s)

    def test_missing_dependency(self):
        self.s["tasks"][0]["dependencies"] = ["unknown"]
        with self.assertRaises(ValueError): evaluate(self.s)

    def test_duplicate_dependency(self):
        self.s["tasks"][1]["dependencies"] *= 2
        with self.assertRaises(ValueError): evaluate(self.s)

    def test_duplicate_evidence(self):
        self.s["evidence"].append(self.s["evidence"][0])
        with self.assertRaises(ValueError): evaluate(self.s)

    def test_unplanned_evidence(self):
        self.s["evidence"][0]["id"] = "unused"
        with self.assertRaises(ValueError): evaluate(self.s)

    def test_empty_tasks(self):
        self.s["tasks"] = []
        with self.assertRaises(ValueError): evaluate(self.s)

    def test_empty_evidence_contract(self):
        self.s["tasks"][0]["evidence_ids"] = []
        with self.assertRaises(ValueError): evaluate(self.s)

    def test_duplicate_approval(self):
        self.s["approvals"].append(self.s["approvals"][0])
        with self.assertRaises(ValueError): evaluate(self.s)

    def test_dual_role(self):
        self.s["actors"].append({"id":"maker","role":"reviewer"})
        with self.assertRaises(ValueError): evaluate(self.s)

    def test_hash_shape(self):
        self.s["evidence"][0]["sha256"] = "x"
        with self.assertRaises(ValueError): evaluate(self.s)

    def test_input_order_independent(self):
        r = evaluate(self.s)
        for k in ("actors","tasks","evidence","approvals"):
            self.s[k].reverse()
        self.assertEqual(evaluate(self.s), r)

    def test_cli(self):
        r = subprocess.run([sys.executable,"-m","close_evidence_room","examples/fictional-close.json"],capture_output=True,text=True)
        self.assertEqual(r.returncode,0)
        self.assertFalse(json.loads(r.stdout)["close_authorized"])
        self.assertNotIn("SYNTHETIC BANK CHECK",r.stdout)

    def test_cli_duplicate_key(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"invalid.json"
            p.write_text('{"period":1,"period":2}')
            r=subprocess.run([sys.executable,"-m","close_evidence_room",str(p)],capture_output=True,text=True)
        self.assertEqual(r.returncode,2)
        self.assertFalse(r.stdout)

    def test_bad_period(self):
        self.s["period"]["end"] = self.s["period"]["start"]
        with self.assertRaises(ValueError): evaluate(self.s)

    def test_long_chain(self):
        self.s["tasks"] = [{"id":f"T{i}", "preparer":"maker",
                            "dependencies":[f"T{i-1}"] if i else [],
                            "evidence_ids":["E"]} for i in range(1000)]
        self.s["evidence"] = []
        self.s["approvals"] = []
        r = evaluate(self.s)
        self.assertEqual(len(r["controls"]),1000)
        self.assertEqual(r["controls"][-1]["task_id"],"T999")
        self.assertTrue(all(x["status"]=="blocked" for x in r["controls"]))
