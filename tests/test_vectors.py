"""The webhook vectors' signatures are recomputed from their signing record."""

from __future__ import annotations

import base64
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from tools import vectors
from tools.common import CheckError, load_json


def _vector(name: str) -> dict[str, Any]:
    document: dict[str, Any] = load_json(vectors.VECTORS / f"{name}.json")
    return document


class SignatureRecordTest(unittest.TestCase):
    def test_every_committed_vector_recomputes(self) -> None:
        for path in sorted(vectors.VECTORS.glob("*.json")):
            with self.subTest(vector=path.stem):
                self.assertEqual(vectors.check_signatures(path.stem, load_json(path)), [])

    def test_a_wrong_join_is_caught(self) -> None:
        vector = _vector("valid-v1-1")
        vector["signedWith"]["join"] = "timestamp.body"
        self.assertIn("hmac disagrees", "\n".join(vectors.check_signatures("x", vector)))

    def test_an_edited_header_must_be_recorded(self) -> None:
        vector = _vector("valid-v1-1")
        vector["signedWith"]["signatureHeaderEdited"] = True
        self.assertIn("signatureHeaderEdited", "\n".join(vectors.check_signatures("x", vector)))

    def test_vectors_use_the_scenario_clock(self) -> None:
        self.assertEqual(_vector("valid-v1-1")["now"], 1796126400)


class RecordedBodyTest(unittest.TestCase):
    def test_a_recorded_body_is_the_file_byte_for_byte(self) -> None:
        for name, recipe in ((r.id, r) for r in vectors.RECIPES):
            source = vectors.BODIES[recipe.body]
            if "recorded" not in source:
                continue
            with self.subTest(vector=name):
                vector = _vector(name)
                body = base64.b64decode(vector["body"]["base64"])
                self.assertEqual(body, (vectors.RECORDED / source["recorded"]).read_bytes())
                self.assertEqual(vector["provenance"]["kind"], "server-test")
                self.assertEqual(vectors.check_signatures(name, vector), [])

    def test_a_recorded_body_off_its_sha256_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            copy = Path(scratch)
            for path in vectors.RECORDED.iterdir():
                (copy / path.name).write_bytes(path.read_bytes())
            # one byte of reformatting, as an editor might add
            target = copy / "no-results-v1.json"
            target.write_bytes(target.read_bytes() + b"\n")
            with (
                mock.patch.object(vectors, "RECORDED", copy),
                self.assertRaisesRegex(CheckError, "no-results-v1.json doesn't match"),
            ):
                vectors.recorded_bodies()


def _committed() -> dict[str, dict[str, Any]]:
    return {path.stem: load_json(path) for path in vectors.VECTORS.glob("*.json")}


class DerivedChecksTest(unittest.TestCase):
    def test_the_committed_v1_pairs_match(self) -> None:
        self.assertEqual(vectors.check_v1_pairs(_committed()), [])

    def test_a_v1_event_off_its_v1_1_event_is_caught(self) -> None:
        committed = _committed()
        search = committed["v1-full-success-depth-3"]["expect"]["event"]["search"]
        search["queries"][0]["results"][1]["position"] = [3]
        problems = "\n".join(vectors.check_v1_pairs(committed))
        self.assertIn("v1-full-success-depth-3.json: the normalised v1 event differs", problems)

    def test_a_v1_event_dropping_a_partial_failures_queries_is_caught(self) -> None:
        committed = _committed()
        committed["v1-partial-failure"]["expect"]["event"]["search"]["queries"] = []
        problems = "\n".join(vectors.check_v1_pairs(committed))
        self.assertIn("v1-partial-failure.json: the normalised v1 event differs", problems)

    def test_a_v1_event_with_a_status_v1_cant_know_is_caught(self) -> None:
        committed = _committed()
        query = committed["v1-partial-failure"]["expect"]["event"]["search"]["queries"][1]
        query["status"] = "error"
        self.assertTrue(vectors.check_v1_pairs(committed))

    def test_the_sandbox_v1_body_has_no_copies_and_pairs_with_its_v1_1_body(self) -> None:
        vector = _vector("v1-sandbox-plain-tree")
        body = json.loads(base64.b64decode(vector["body"]["base64"]))
        self.assertNotIn("event_id", body)
        results = body["queries"][0]["results"]
        self.assertEqual(len(results), 1)
        self.assertNotIn("position", results[0])
        self.assertEqual(vectors.V1_PAIRS["v1-sandbox-plain-tree"], "valid-sandbox-environment")

    def test_the_event_header_names_the_bodys_event_type(self) -> None:
        for name in (
            "valid-v1-1",
            "valid-sandbox-environment",
            "tolerance-300-past",
            "v1-1-full-success-depth-3",
        ):
            with self.subTest(vector=name):
                self.assertEqual(vectors.check_event_header(name, _vector(name)), [])
        vector = _vector("valid-v1-1")
        vector["headers"] = [
            [n, "search_started" if n == "X-Alsoasked-Webhook-Event" else v]
            for n, v in vector["headers"]
        ]
        self.assertIn(
            "X-AlsoAsked-Webhook-Event search_started isn't search_succeeded",
            "\n".join(vectors.check_event_header("x", vector)),
        )

    def test_reads_follow_the_cap_and_content_length(self) -> None:
        for name in ("request-over-cap-content-length", "request-over-cap-chunked"):
            with self.subTest(vector=name):
                self.assertEqual(vectors.check_reads(name, _vector(name)), [])
        chunked = _vector("request-over-cap-chunked")
        chunked["reads"]["maxChunksRead"] = 25
        self.assertIn("the cap gives 5", "\n".join(vectors.check_reads("x", chunked)))
        declared = _vector("request-over-cap-content-length")
        declared["headers"][0][1] = "100"
        self.assertIn("isn't the body's", "\n".join(vectors.check_reads("x", declared)))
        refused = _vector("request-over-cap-content-length")
        del refused["reads"]["cancelled"]
        self.assertIn("reads.cancelled must be true", "\n".join(vectors.check_reads("x", refused)))

    def test_an_overlay_exemption_needs_a_body_that_breaks_the_overlay(self) -> None:
        from tools import scenarios  # noqa: PLC0415 - jsonschema is a dev dependency

        checker = scenarios.Checker()
        exempt = _vector("unknown-fields-every-level")
        self.assertEqual(vectors.check_bodies("x", exempt, checker), [])
        del exempt["overlayExempt"]
        self.assertIn(
            "breaks the strict spec overlay", "\n".join(vectors.check_bodies("x", exempt, checker))
        )
        valid = _vector("valid-v1-1")
        valid["overlayExempt"] = "no reason"
        self.assertIn("but the body passes", "\n".join(vectors.check_bodies("x", valid, checker)))

    def test_a_malformed_expectation_needs_an_undecodable_body(self) -> None:
        vector = _vector("valid-v1-1")
        vector["expect"] = {"error": {"class": "WebhookMalformedBodyError"}}
        problems = vectors.check_bodies("x", vector, None)
        self.assertIn(
            "expects WebhookMalformedBodyError, but the body decodes", "\n".join(problems)
        )
        self.assertEqual(
            vectors.check_bodies("y", _vector("signed-empty-body"), None),
            [],
        )


if __name__ == "__main__":
    unittest.main()
