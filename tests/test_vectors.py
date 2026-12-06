"""The webhook vectors' signatures are recomputed from their signing record."""

from __future__ import annotations

import unittest
from typing import Any

from tools import vectors
from tools.common import load_json


def _vector(name: str) -> dict[str, Any]:
    document: dict[str, Any] = load_json(vectors.VECTORS / f"{name}.json")
    return document


class SignatureRecordTest(unittest.TestCase):
    def test_every_committed_vector_recomputes(self) -> None:
        for path in sorted(vectors.VECTORS.glob("*.json")):
            with self.subTest(vector=path.stem):
                self.assertEqual(vectors.check_signatures(path.stem, load_json(path)), [])

    def test_a_wrong_join_is_caught(self) -> None:
        vector = _vector("timestamp-first-join")
        vector["signedWith"]["join"] = "body.timestamp"
        self.assertIn("hmac disagrees", "\n".join(vectors.check_signatures("x", vector)))

    def test_an_edited_header_must_be_recorded(self) -> None:
        vector = _vector("uppercase-signature")
        vector["signedWith"]["signatureHeaderEdited"] = False
        self.assertIn("signatureHeaderEdited", "\n".join(vectors.check_signatures("x", vector)))

    def test_vectors_use_the_scenario_clock(self) -> None:
        self.assertEqual(_vector("valid-v1-1")["now"], 1796126400)


if __name__ == "__main__":
    unittest.main()
