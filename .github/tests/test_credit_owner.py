"""Owner parity: the gate constant and the JSON owner file must not drift."""

import importlib.util
import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


def load_gate():
    spec = importlib.util.spec_from_file_location(
        "publication_gate", ROOT / ".credit-guard" / "publication_gate.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CreditOwnerParity(unittest.TestCase):
    def test_owners_match_credit_owner_json(self):
        gate = load_gate()
        recorded = json.loads(
            (ROOT / ".github" / "credit-owner.json").read_text(encoding="utf-8")
        )["owners"]
        self.assertEqual(sorted(gate.OWNERS), sorted(recorded))


if __name__ == "__main__":
    unittest.main()
