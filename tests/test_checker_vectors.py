"""The checker vectors: the reference matcher agrees with each, and a wrong matcher is caught."""

from __future__ import annotations

import copy
import unittest

from tools import checker_vectors
from tools.common import load_json


class CheckerVectorsTest(unittest.TestCase):
    def test_the_committed_vectors_pass(self) -> None:
        self.assertEqual(checker_vectors.check(), [])

    def test_every_key_has_a_failing_vector(self) -> None:
        keys = {v["key"] for v in load_json(checker_vectors.VECTORS)["vectors"] if v["mustFail"]}
        self.assertEqual(keys - {"unknown"}, checker_vectors.KEYS)

    def test_a_matcher_that_ignores_the_trimmed_key_is_caught(self) -> None:
        vector = next(
            v
            for v in load_json(checker_vectors.VECTORS)["vectors"]
            if v["id"] == "api-key-trimmed-in-message"
        )
        lenient = copy.deepcopy(vector)
        lenient["secrets"] = [secret.rstrip("\n") + "\n" for secret in vector["secrets"]]
        lenient["actual"]["strings"] = ["Invalid API key"]
        self.assertIsNone(checker_vectors.matches(lenient))
        self.assertIsNotNone(checker_vectors.matches(vector))


if __name__ == "__main__":
    unittest.main()
