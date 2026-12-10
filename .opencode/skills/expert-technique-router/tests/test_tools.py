import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

v = load("validate_checkpoint")
installer = load("install")

class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.d = json.loads((ROOT / "examples/checkpoint.json").read_text())
    def test_example(self):
        self.assertEqual(v.validate(self.d), [])
    def test_complete_rejects_pending(self):
        self.d.update(status="COMPLETE", next_action="")
        self.assertTrue(v.validate(self.d))
    def test_valid_complete(self):
        self.d.update(status="COMPLETE", next_action="")
        self.d['acceptance'][1].update(status="PASS", evidence=["receipt-2"])
        self.assertEqual(v.validate(self.d), [])
    def test_pass_requires_evidence(self):
        self.d['acceptance'][0]['evidence'] = []
        self.assertTrue(v.validate(self.d))
    def test_duplicate_acceptance(self):
        self.d['acceptance'].append(copy.deepcopy(self.d['acceptance'][0]))
        self.assertTrue(v.validate(self.d))
    def test_bad_values(self):
        for key, val in [('cycle', True), ('units_completed', -1), ('schema_version', 1.0), ('status', []), ('acceptance', {}), ('scope', []), ('operations', None)]:
            with self.subTest(key=key):
                d = copy.deepcopy(self.d); d[key] = val
                self.assertTrue(v.validate(d))
    def test_ambiguous_operation_blocks_complete(self):
        self.d.update(status="COMPLETE", next_action="")
        self.d['acceptance'][1].update(status="PASS", evidence=["receipt-2"])
        self.d['operations'] = [{"key":"op-1", "action":"write", "status":"UNCERTAIN", "evidence":[]}]
        self.assertTrue(v.validate(self.d))
    def test_duplicate_json_and_nan(self):
        for s in ['{"x":1,"x":2}', '{"x":NaN}']:
            with self.assertRaises(ValueError):
                json.loads(s, object_pairs_hook=v.unique_pairs, parse_constant=v.reject_constant)
    def test_blocker_and_partial(self):
        self.d['next_action'] = ''
        self.assertTrue(v.validate(self.d))
        self.d['status'] = 'BLOCKED'
        self.assertTrue(v.validate(self.d))
    def test_operation_duplicate(self):
        row = {"key":"op-1", "action":"write", "status":"INTENDED", "evidence":[]}
        self.d['operations'] = [row, row]
        self.assertTrue(v.validate(self.d))

class InstallTests(unittest.TestCase):
    def test_fresh_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as t:
            dest = installer.install(t)
            for f in installer.FILES:
                self.assertEqual((dest / f).read_bytes(), (ROOT / f).read_bytes())
            marker = dest / 'SKILL.md'; marker.write_text('existing')
            with self.assertRaises(FileExistsError):
                installer.install(t)
            self.assertEqual(marker.read_text(), 'existing')
    def test_missing_root(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(FileNotFoundError):
                installer.install(Path(t) / 'not-present')

if __name__ == '__main__':
    unittest.main()
