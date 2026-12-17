"""Validate the scenarios and keep the scenario manifest in step with them.

Usage:
    python tools/scenarios.py expand     # rewrite scenarios/expanded/, examples/expanded/, manifest
    python tools/scenarios.py manifest   # rewrite scenarios/manifest.json
    python tools/scenarios.py check      # expansion drift, schema, structure, overlay, headers,
                                         # manifest, bodies, backlog

Authored sources live in scenarios/src/ and examples/src/; tools/expand.py turns them into the
expanded files that runners and the mock server read. `check` needs the locked `jsonschema` dev
dependency (`uv run --locked`).
"""

from __future__ import annotations

import argparse
import base64
import copy
import gzip
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools import expand
from tools.common import LANGUAGES, ROOT, load_json, merge_case, sha256_file, write_json

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

SCENARIOS = ROOT / "scenarios"
EXPANDED = expand.SCENARIO_EXPANDED
SCHEMA_PATH = SCENARIOS / "schema" / "scenario.schema.json"
MANIFEST = SCENARIOS / "manifest.json"
BACKLOG = SCENARIOS / "backlog.json"
OVERLAY_ALLOW = SCENARIOS / "overlay-allow.json"
BODIES_PROVENANCE = SCENARIOS / "bodies-provenance.json"
REQUIRES = ROOT / "contract" / "requires.json"
PASSES = ("in-process", "socket")
FIXTURE_KEYS = {"spec", "fixture", "patch", "note"}
# Headers any HTTP response may carry, besides the ones the spec declares per operation and status.
STANDARD_HEADERS = {
    "content-type",
    "content-length",
    "content-encoding",
    "date",
    "vary",
    "cf-ray",
    "server",
    "connection",
    "transfer-encoding",
    "location",
    "allow",
    "cache-control",
    # The security headers the web origin's nginx adds to every response (`add_header ... always`
    # in also-asked-web's default.conf), so they reach SDKs on every reply, the limiter's 429 too.
    "x-content-type-options",
    "referrer-policy",
    "strict-transport-security",
    "x-frame-options",
    "permissions-policy",
    "content-security-policy",
    "x-xss-protection",
}
TYPED_OUTSIDE_SPEC = {"unknown_endpoint": 404, "method_not_allowed": 405}
CONNECTION_FAULTS = {"reset-before-write", "reset-after-write", "timeout"}
CALL_CONCEPTS = ("op.", "helper.", "method.")
WEBHOOK_VECTOR_CONCEPTS = {
    "helper.verifyWebhook",
    "helper.verifyWebhook.request",
    "helper.signWebhookForTesting",
}
PLACEHOLDER = re.compile(r"\{([A-Za-z]+(?:\.[A-Za-z0-9_]+)*)\}")


def message_symbols() -> dict[str, dict[str, str]]:
    """Return each names.json concept's symbol, per language, without its package prefix."""
    rows = load_json(ROOT / "contract" / "names.json")["rows"]
    symbols: dict[str, dict[str, str]] = {}
    for row in rows:
        for language, cell in row.get("cells", {}).items():
            if isinstance(cell, dict) and "symbol" in cell:
                symbols.setdefault(row["id"], {})[language] = str(cell["symbol"]).rsplit(".", 1)[-1]
    return symbols


def message_part_problems(part: object, symbols: dict[str, dict[str, str]]) -> list[str]:
    """Return why one message part isn't a valid key phrase or concept placeholder."""
    if not isinstance(part, str) or not part.strip():
        return [f"message part {part!r} is not a non-empty string"]
    problems = []
    for match in PLACEHOLDER.finditer(part):
        name = match.group(1)
        if name.startswith("call."):
            problems.append(
                f"message part {part!r} names a per-language call form {{{name}}}; "
                "call forms are no longer pinned"
            )
        elif name not in symbols:
            problems.append(f"message part {part!r} names {{{name}}}, which isn't in names.json")
    return problems


def _message_expectations(node: object, path: str) -> list[tuple[str, dict[str, Any]]]:
    if isinstance(node, dict):
        out: list[tuple[str, dict[str, Any]]] = []
        if "messageContains" in node or "messageNotContains" in node:
            out.append((path, node))
        for key, value in node.items():
            if key not in {"messageContains", "messageNotContains"}:
                out.extend(_message_expectations(value, f"{path}/{key}"))
        return out
    if isinstance(node, list):
        out = []
        for index, value in enumerate(node):
            out.extend(_message_expectations(value, f"{path}/{index}"))
        return out
    return []


def check_messages() -> list[str]:
    """Return every scenario source whose message expectations aren't simplified key phrases."""
    symbols = message_symbols()
    problems: list[str] = []
    for path in sorted((ROOT / "scenarios" / "src").rglob("*.json")):
        data = load_json(path)
        for where, node in _message_expectations(data, ""):
            label = f"{path.relative_to(ROOT).as_posix()}{where}"
            problems.extend(message_expectation_problems(label, node, symbols))
    errors = load_json(ROOT / "contract" / "errors.json")
    for key in ("templates", "callForms"):
        if key in errors:
            problems.append(f"contract/errors.json still carries {key}")
    return problems


def message_expectation_problems(
    label: str, node: dict[str, Any], symbols: dict[str, dict[str, str]] | None = None
) -> list[str]:
    """Return why one error expectation's message fields aren't simplified key phrases."""
    symbols = symbols or message_symbols()
    problems = []
    if "messageNotContains" in node:
        problems.append(f"{label}: messageNotContains is no longer supported")
    wants = node.get("messageContains", [])
    if not isinstance(wants, list) or len(wants) > 1:
        problems.append(f"{label}: messageContains must list at most one key phrase")
        return problems
    for part in wants:
        problems.extend(f"{label}: {problem}" for problem in message_part_problems(part, symbols))
    return problems


def step_arguments() -> dict[str, set[str]]:  # noqa: C901 - one owner rule per contract row
    """Derive each callable concept's scenario arguments from the names contract.

    The webhook helpers take a vector name rather than the concept-level raw
    body, headers, signing key and timestamp, so those three override the
    names-table arguments with `vector`.
    """
    rows = load_json(ROOT / "contract" / "names.json")["rows"]

    def callable_concept(name: object) -> bool:
        return isinstance(name, str) and name.startswith(CALL_CONCEPTS)

    arguments: dict[str, set[str]] = {
        row["id"]: set() for row in rows if callable_concept(row["id"])
    }
    for row in rows:
        if not row["id"].startswith(("input.", "arg.", "call.")):
            continue
        name = row["id"].split(".", 1)[1]
        if name == "cancellation":
            continue
        owners = set()
        if callable_concept(row.get("owner")):
            owners.add(row["owner"])
        owners.update(owner for owner in row.get("alsoOwners", []) if callable_concept(owner))
        for cell in row.get("cells", {}).values():
            if callable_concept(cell.get("owner")):
                owners.add(cell["owner"])
            owners.update(owner for owner in cell.get("alsoOwners", []) if callable_concept(owner))
        for owner in owners:
            if owner in arguments:
                arguments[owner].add(name)
    for concept in WEBHOOK_VECTOR_CONCEPTS:
        arguments[concept] = {"vector"}
    return arguments


def defaults_dump() -> dict[str, Any]:
    """Return the defaults dump a client built without options must give (CONTRACT.md)."""
    defaults = load_json(ROOT / "contract" / "defaults.json")
    return {
        **{
            entry["name"]: entry["default"]
            for entry in defaults["options"]
            if entry["default"] is not None
        },
        **{entry["name"]: entry["value"] for entry in defaults["limits"]},
        "iterateSearchesCount": defaults["iterateSearchesCount"],
    }


STEP_ARGUMENTS = step_arguments()
IMF_FIXDATE = re.compile(
    r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun), [0-9]{2} (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) "
    r"[0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2} GMT"
)


def scenario_files() -> Iterator[Path]:
    """Yield every expanded scenario file, sorted."""
    yield from sorted(EXPANDED.rglob("*.json"))


def build_manifest() -> dict[str, Any]:
    """Build the scenario manifest from the scenario files."""
    entries = []
    for path in scenario_files():
        scenario = load_json(path)
        calls = sorted(
            {step["call"] for step in scenario["steps"] if "call" in step}
            | {call["call"] for step in scenario["steps"] for call in step.get("parallel", [])}
        )
        entry: dict[str, Any] = {
            "id": scenario["id"],
            "file": path.relative_to(ROOT).as_posix(),
            "tags": scenario["tags"],
            "calls": calls,
            "cases": [
                {"name": name, **{k: case[k] for k in ("onlyFor", "requires") if k in case}}
                for name, case in sorted(scenario.get("cases", {}).items())
            ],
        }
        if "onlyFor" in scenario:
            entry["onlyFor"] = scenario["onlyFor"]
        if "requires" in scenario:
            entry["requires"] = scenario["requires"]
        if "negativeControlKey" in scenario:
            entry["negativeControlKey"] = scenario["negativeControlKey"]
        entries.append(entry)
    return {
        "$comment": (
            "Generated by tools/scenarios.py from the expanded scenario files. Do not edit. "
            "Runners report every id here."
        ),
        "schemaVersion": "0.1",
        "count": len(entries),
        "negativeControls": [e["id"] for e in entries if "negative-control" in e["tags"]],
        "conditions": [
            {key: condition[key] for key in ("requires", "passes", "languages") if key in condition}
            for condition in load_json(REQUIRES)["conditions"]
        ],
        "vectors": [
            {"name": path.stem, **({"onlyFor": v["onlyFor"]} if "onlyFor" in v else {})}
            for path in sorted((ROOT / "webhooks" / "vectors").glob("*.json"))
            for v in [load_json(path)]
        ],
        "scenarios": entries,
    }


def strict_overlay(spec: dict[str, Any]) -> dict[str, Any]:
    """Return the spec's components with every object schema closed to unknown properties."""
    components = copy.deepcopy(spec["components"])
    schemas = components["schemas"]
    event = schemas["SearchStatusChangedEvent"]
    head, tail = event["allOf"]
    base = schemas[tail["$ref"].rsplit("/", 1)[-1]]
    schemas["SearchStatusChangedEvent"] = {
        "type": "object",
        "properties": {**head["properties"], **base["properties"]},
        "required": [*head["required"], *base["required"]],
    }

    def close(node: object) -> None:
        if isinstance(node, dict):
            if "properties" in node:
                node["unevaluatedProperties"] = False
            node.pop("discriminator", None)
            for value in node.values():
                close(value)
        elif isinstance(node, list):
            for value in node:
                close(value)

    close(schemas)
    result: dict[str, Any] = components
    return result


def reply_body_json(reply: dict[str, Any]) -> object | None:
    """Return the reply body as parsed JSON, or None when it isn't JSON."""
    body = reply.get("body")
    if not isinstance(body, dict):
        return None
    if "json" in body:
        value: object = body["json"]
        return value
    if "file" in body and body["file"].endswith(".json"):
        parsed: object = load_json(SCENARIOS / body["file"])
        return parsed
    return None


class Checker:
    """Checks expanded scenarios and examples against the schema, the spec and their scripts."""

    def __init__(self) -> None:
        """Load the schema, the strict spec overlay and the contract files."""
        import jsonschema  # noqa: PLC0415 - a locked dev dependency, only needed by `check`
        import referencing  # noqa: PLC0415
        import referencing.jsonschema  # noqa: PLC0415

        self.jsonschema = jsonschema
        self.problems: list[str] = []
        schema = load_json(SCHEMA_PATH)
        jsonschema.Draft202012Validator.check_schema(schema)
        self.validator = jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.FormatChecker()
        )
        self.spec = load_json(ROOT / "spec" / "openapi.json")
        overlay = {"$id": "urn:overlay", "components": strict_overlay(self.spec)}
        resource = referencing.Resource.from_contents(
            overlay, default_specification=referencing.jsonschema.DRAFT202012
        )
        self.registry: Any = referencing.Registry().with_resource("urn:overlay", resource)
        allow = load_json(OVERLAY_ALLOW)["allow"]
        self.allowed = {(item["scenario"], item["exchange"]) for item in allow}
        self.allow_used: set[tuple[str, str]] = set()
        self.allow_passing: set[tuple[str, str]] = set()
        self.vectors = {p.stem for p in (ROOT / "webhooks" / "vectors").glob("*.json")}
        self.errors = {
            entry["name"] for entry in load_json(ROOT / "contract" / "errors.json")["classes"]
        }
        self.concepts = {row["id"] for row in load_json(ROOT / "contract" / "names.json")["rows"]}
        self.conditions = {item["requires"]: item for item in load_json(REQUIRES)["conditions"]}

    def problem(self, where: str, text: str) -> None:
        """Record a problem."""
        self.problems.append(f"{where}: {text}")

    def check_file(self, path: Path) -> None:
        """Check one expanded scenario file."""
        where = path.relative_to(ROOT).as_posix()
        scenario = load_json(path)
        errors = sorted(self.validator.iter_errors(scenario), key=lambda e: list(e.absolute_path))
        for error in errors:
            self.problem(
                where, f"schema: {'/'.join(map(str, error.absolute_path))}: {error.message}"
            )
        if errors:
            return
        expected_id = path.relative_to(EXPANDED).with_suffix("").as_posix()
        if scenario["id"] != expected_id:
            self.problem(where, f"id must be {expected_id}, the file's path")
        self._check_references(where, scenario)
        self._check_case_references(where, scenario)
        self._check_defaults(where, scenario["expect"])
        self._check_requires(where, scenario)
        for exchanges in [
            scenario["exchanges"],
            *(c.get("exchanges", []) for c in scenario.get("cases", {}).values()),
        ]:
            for exchange in exchanges:
                self.check_exchange(where, scenario["id"], exchange)

    def _check_references(self, where: str, scenario: dict[str, Any]) -> None:  # noqa: C901, PLR0912 - one branch per contract rule
        step_ids: list[str] = []
        for step in scenario["steps"]:
            step_ids.append(step["id"])
            step_ids.extend(call["id"] for call in step.get("parallel", []))
            calls = [step, *step.get("parallel", [])]
            for call in calls:
                concept = call.get("call")
                if concept and concept not in self.concepts:
                    self.problem(where, f"step {call['id']}: {concept} isn't a names.json concept")
                if concept in STEP_ARGUMENTS:
                    unknown = sorted(set(call.get("args", {})) - STEP_ARGUMENTS[concept])
                    if unknown:
                        self.problem(
                            where,
                            f"step {call['id']}: unknown argument(s) {', '.join(unknown)}",
                        )
                vector = call.get("args", {}).get("vector")
                if vector is not None and vector not in self.vectors:
                    self.problem(where, f"step {call['id']}: no webhook vector {vector}")
            if "cancel" in step and step["cancel"] not in step_ids:
                self.problem(where, f"step {step['id']} cancels unknown step {step['cancel']}")
        if len(step_ids) != len(set(step_ids)):
            self.problem(where, "step ids must be unique")
        seen: list[str] = []
        for exchange in scenario["exchanges"]:
            if exchange.get("step") and exchange["step"] not in step_ids:
                self.problem(where, f"exchange {exchange['id']}: unknown step {exchange['step']}")
            same = exchange["request"].get("sameIdempotencyKeyAs")
            if same is not None and same not in seen:
                self.problem(
                    where,
                    f"exchange {exchange['id']}: sameIdempotencyKeyAs {same} "
                    "isn't an earlier exchange",
                )
            seen.append(exchange["id"])
        if len(seen) != len(set(seen)):
            self.problem(where, "exchange ids must be unique")
        for step_id, outcome in scenario["expect"]["steps"].items():
            if step_id not in step_ids:
                self.problem(where, f"expect.steps names unknown step {step_id}")
            error = outcome.get("error")
            if error and error["class"] not in self.errors:
                self.problem(
                    where, f"expect.steps.{step_id}: {error['class']} isn't in errors.json"
                )
        for exchange_id in scenario["expect"].get("distinctIdempotencyKeys", []):
            if exchange_id not in seen:
                self.problem(where, f"distinctIdempotencyKeys names unknown exchange {exchange_id}")
        for step_id in scenario["expect"].get("distinctSteps", []):
            if step_id not in step_ids:
                self.problem(where, f"distinctSteps names unknown step {step_id}")

    def _check_case_references(self, where: str, scenario: dict[str, Any]) -> None:
        """Check each case's merged exchanges and expectations like the scenario's own."""
        for name, case in scenario.get("cases", {}).items():
            merged = merge_case(scenario, case)
            self._check_references(f"{where} case {name}", merged)
            if "expect" in case:
                self._check_defaults(f"{where} case {name}", case["expect"])

    def _check_defaults(self, where: str, expect: dict[str, Any]) -> None:
        """Compare an expected defaults dump at construction with contract/defaults.json."""
        value = expect.get("construct", {}).get("value")
        if not isinstance(value, dict) or "defaults" not in value:
            return
        expected = defaults_dump()
        dumped = value["defaults"]
        for name in sorted(set(expected) | set(dumped)):
            if name not in dumped:
                self.problem(where, f"expect.construct.value.defaults lacks {name} (defaults.json)")
            elif name not in expected:
                self.problem(
                    where, f"expect.construct.value.defaults.{name} isn't in defaults.json"
                )
            elif dumped[name] != expected[name]:
                self.problem(
                    where,
                    f"expect.construct.value.defaults.{name} is {dumped[name]!r}; "
                    f"defaults.json gives {expected[name]!r}",
                )

    def _check_requires(self, where: str, scenario: dict[str, Any]) -> None:
        """Each `requires` is a condition of contract/requires.json a language it runs in may claim.

        A negative control has none: its in-process pass is what proves the runner's matcher, and
        it is never not-applicable (CONTRACT.md, "Runners").
        """
        variants = [
            (where, scenario),
            *((f"{where} case {name}", case) for name, case in scenario.get("cases", {}).items()),
        ]
        languages = set(scenario.get("onlyFor", LANGUAGES))
        for label, variant in variants:
            if "requires" not in variant:
                continue
            if "negative-control" in scenario["tags"]:
                self.problem(label, "a negative control can't have a `requires`")
            condition = self.conditions.get(variant["requires"])
            if condition is None:
                self.problem(
                    label,
                    f"requires {variant['requires']!r} isn't a condition of contract/requires.json",
                )
                continue
            runs_in = set(variant.get("onlyFor", languages))
            if not runs_in & set(condition.get("languages", LANGUAGES)):
                self.problem(
                    label,
                    f"requires {variant['requires']!r}, which none of its languages may claim",
                )

    def check_exchange(self, where: str, scenario_id: str, exchange: dict[str, Any]) -> None:
        """Check one exchange's request expectation and reply against the spec."""
        request = exchange["request"]
        label = f"{where} exchange {exchange['id']}"
        self.check_request(label, request)
        self.check_reply(
            label,
            (scenario_id, exchange["id"]),
            request["method"],
            request["path"],
            exchange["reply"],
        )

    def check_request(self, label: str, request: dict[str, Any]) -> None:
        """Validate an expected JSON request body against the operation's request body schema."""
        body = request.get("body")
        if not isinstance(body, dict) or "json" not in body or "outsideSpec" in request:
            return
        found = expand.spec_operation(self.spec, request["method"], request["path"])
        content = (found[1] if found else {}).get("requestBody", {})
        if "$ref" in content:
            content = expand.pointer_get(self.spec, content["$ref"])
        schema = content.get("content", {}).get("application/json", {}).get("schema")
        if schema is None:
            self.problems.append(
                f"{label}: the spec has no JSON request body for "
                f"{request['method']} {request['path']}"
            )
            return
        failures = self.overlay_failures(schema, body["json"])
        if failures:
            self.problems.append(
                f"{label}: request body breaks the strict spec overlay: {failures[0]}"
            )

    def check_reply(  # noqa: C901, PLR0912 - one branch per contract rule
        self, label: str, key: tuple[str, str], method: str, path: str, reply: dict[str, Any]
    ) -> None:
        """Check a reply's files, status, headers (both ways, with values) and JSON body."""
        for name in ("body", "encoding"):
            ref = reply.get(name) or {}
            file = ref.get("file") if isinstance(ref, dict) else None
            if file and not (SCENARIOS / file).is_file():
                self.problems.append(f"{label}: missing {file}")
        if "status" not in reply:
            if reply.get("fault") not in CONNECTION_FAULTS:
                self.problems.append(
                    f"{label}: a reply without a status must be a connection fault"
                )
            return
        status = reply["status"]
        response = expand.spec_response(self.spec, method, path, status)
        if response is None:
            if "outsideSpec" not in reply:
                self.problems.append(
                    f"{label}: {method} {path} {status} isn't in the spec; "
                    "give the reply an outsideSpec reason"
                )
        else:
            departures = self.check_reply_headers(
                label, reply, response, f"{method} {path} {status}"
            )
            if "outsideSpec" in reply and not departures:
                self.problems.append(f"{label}: outsideSpec is set, but the reply follows the spec")
        body = reply_body_json(reply)
        if body is None:
            return
        schema = None
        if response is not None:
            schema = response.get("content", {}).get("application/json", {}).get("schema")
        elif isinstance(body, dict) and TYPED_OUTSIDE_SPEC.get(str(body.get("status"))) == status:
            schema = {"$ref": "#/components/schemas/Error"}
        if schema is None:
            return
        failures = self.overlay_failures(schema, body)
        if failures and key in self.allowed:
            self.allow_used.add(key)
        elif failures:
            self.problems.append(
                f"{label}: body breaks the strict spec overlay at {failures[0]}; "
                "add it to scenarios/overlay-allow.json with a reason if that is the point"
            )
        elif key in self.allowed:
            self.allow_passing.add(key)
            self.problems.append(
                f"{label}: allow-listed in overlay-allow.json but the body passes the overlay"
            )

    def check_reply_headers(  # noqa: C901 - one branch per contract rule
        self, label: str, reply: dict[str, Any], response: dict[str, Any], operation: str
    ) -> list[str]:
        """Check a reply's headers against the spec both ways; return the deliberate departures."""
        declared = {}
        for name, header in response.get("headers", {}).items():
            resolved = expand.pointer_get(self.spec, header["$ref"]) if "$ref" in header else header
            declared[name.lower()] = (name, resolved.get("schema", {}))
        sent = {name.lower(): value for name, value in reply.get("headers", [])}
        omitted = {name.lower() for name in reply.get("omitHeaders", [])}
        departures = []
        for name, _ in reply.get("headers", []):
            if name.lower() not in declared and name.lower() not in STANDARD_HEADERS:
                # A header the spec doesn't declare, such as Cloudflare's Retry-After on a 500,
                # is a departure that outsideSpec must explain.
                departures.append(name)
                if "outsideSpec" not in reply:
                    self.problems.append(
                        f"{label}: header {name} isn't declared for {operation}; "
                        "give the reply an outsideSpec reason"
                    )
        for lower, (name, schema) in declared.items():
            if lower in sent:
                problem = header_value_problem(sent[lower], schema)
                if problem is None:
                    continue
                departures.append(name)
                if "outsideSpec" not in reply:
                    self.problems.append(
                        f"{label}: {name} {sent[lower]!r} {problem}; "
                        "give the reply an outsideSpec reason"
                    )
            elif lower in omitted:
                departures.append(name)
            elif lower not in expand.ABSENT_UNLESS_GIVEN:
                self.problems.append(
                    f"{label}: the spec declares {name} for {operation}; "
                    "send it or list it in omitHeaders"
                )
        return departures

    def overlay_failures(self, schema: dict[str, Any], value: object) -> list[str]:
        """Return where a value breaks a spec schema under the strict overlay."""
        validator = self.jsonschema.Draft202012Validator(
            {"$ref": "urn:overlay" + schema["$ref"]} if "$ref" in schema else schema,
            registry=self.registry,
            format_checker=self.jsonschema.FormatChecker(),
        )
        return [
            f"/{'/'.join(map(str, failure.absolute_path))}: {failure.message[:160]}"
            for failure in validator.iter_errors(value)
        ]

    def check_example(self, path: Path) -> None:
        """Check every reply of an expanded example against the spec."""
        example = load_json(path)
        where = path.relative_to(ROOT).as_posix()
        n = 0
        for route in example["routes"]:
            for reply in route["replies"]:
                n += 1
                self.check_reply(
                    f"{where} {route['method']} {route['path']} reply {n}",
                    (f"examples/{example['name']}", str(n)),
                    route["method"],
                    route["path"],
                    reply,
                )


def header_value_problem(value: str, schema: dict[str, Any]) -> str | None:
    """Return why a header value breaks its declared schema, or None when it fits."""
    if schema.get("type") == "integer":
        if not re.fullmatch(r"[0-9]+", value):
            return "isn't an integer"
        if "minimum" in schema and int(value) < schema["minimum"]:
            return f"is below {schema['minimum']}"
    if "enum" in schema and value not in schema["enum"]:
        return f"isn't one of {schema['enum']}"
    if "pattern" in schema and not re.search(schema["pattern"], value):
        return f"doesn't match {schema['pattern']}"
    if schema.get("format") == "rfc1123-date-time" and not IMF_FIXDATE.fullmatch(value):
        return "isn't an RFC 1123 date"
    return None


def _decoders() -> dict[str, Callable[[bytes], bytes]]:
    """Return the stdlib decoders of the pre-encoded bodies; zstd needs Python 3.14 or later."""
    decoders: dict[str, Callable[[bytes], bytes]] = {"gz": gzip.decompress}
    try:
        from compression import zstd  # type: ignore[import-not-found,unused-ignore]  # noqa: PLC0415
    except ImportError:  # pragma: no cover - Python before 3.14
        return decoders
    decoders["zst"] = zstd.decompress
    return decoders


DECODERS = _decoders()


def _check_bodies() -> list[str]:
    problems = []
    fixtures = expand.expander().fixtures
    provenance = load_json(BODIES_PROVENANCE)["files"]
    on_disk = {
        p.relative_to(SCENARIOS / "bodies").as_posix()
        for p in (SCENARIOS / "bodies").rglob("*")
        if p.is_file()
    }
    for name in sorted(on_disk - set(provenance)):
        problems.append(f"scenarios/bodies/{name} has no entry in scenarios/bodies-provenance.json")
    for name, entry in provenance.items():
        path = SCENARIOS / "bodies" / name
        if not path.is_file():
            problems.append(f"scenarios/bodies-provenance.json lists missing bodies/{name}")
            continue
        if sha256_file(path) != entry["sha256"]:
            problems.append(
                f"scenarios/bodies/{name} changed; byte-exact bodies are never edited by hand"
            )
        if b"\r" in path.read_bytes() and not name.endswith(".b64"):
            problems.append(f"scenarios/bodies/{name} has a CR byte")
        if "fixture" in entry and load_json(path) != fixtures.get(entry["fixture"]):
            problems.append(f"scenarios/bodies/{name} doesn't parse to fixture {entry['fixture']}")
        source = entry.get("of")
        decoder = DECODERS.get(name.rsplit(".", 2)[-2]) if name.endswith(".b64") else None
        if source and decoder is not None:
            decoded = decoder(base64.b64decode(path.read_bytes()))
            if decoded != (SCENARIOS / "bodies" / source).read_bytes():
                problems.append(f"scenarios/bodies/{name} doesn't decode to {source}")
    return problems


def _check_backlog(manifest_ids: set[str]) -> list[str]:
    problems = []
    backlog = load_json(BACKLOG)
    ids = [item["id"] for item in backlog["scenarios"]]
    if len(ids) != len(set(ids)):
        problems.append("scenarios/backlog.json has duplicate ids")
    problems.extend(
        f"scenarios/backlog.json: {item} is written; remove it from the backlog"
        for item in sorted(set(ids) & manifest_ids)
    )
    return problems


def _check_fixtures() -> list[str]:
    problems = []
    for name, entry in load_json(expand.FIXTURES_PATH)["fixtures"].items():
        where = f"scenarios/fixtures.json {name}"
        if set(entry) - FIXTURE_KEYS:
            problems.append(f"{where}: unknown keys {sorted(set(entry) - FIXTURE_KEYS)}")
        if ("spec" in entry) == ("fixture" in entry):
            problems.append(f"{where}: needs exactly one of spec and fixture")
    return problems


def _check_conditions(manifest: dict[str, Any]) -> list[str]:
    """contract/requires.json: known passes and languages, no repeats, and every condition used."""
    problems = []
    where = "contract/requires.json"
    used = {
        item["requires"]
        for entry in manifest["scenarios"]
        for item in [entry, *entry["cases"]]
        if "requires" in item
    }
    seen: set[str] = set()
    for condition in load_json(REQUIRES)["conditions"]:
        text = condition["requires"]
        if text in seen:
            problems.append(f"{where}: {text!r} is listed twice")
        seen.add(text)
        passes = condition.get("passes", [])
        if not passes or set(passes) - set(PASSES):
            problems.append(f"{where}: {text!r} needs passes from {list(PASSES)}")
        if set(condition.get("languages", [])) - set(LANGUAGES):
            problems.append(f"{where}: {text!r} names an unknown language")
        if not condition.get("where"):
            problems.append(f"{where}: {text!r} needs `where`, the stacks it doesn't hold on")
        if text not in used:
            problems.append(f"{where}: no scenario or case requires {text!r}")
    return problems


# Pattern syntax outside what RE2 and ECMAScript share (CONTRACT.md, "Construction, arguments and
# forms"): group extensions such as inline flags, lookaround and named groups, the anchors and
# quoting only one of them has, Unicode classes and POSIX brackets.
FOREIGN_PATTERN = re.compile(r"\(\?|\\[AzZQEpP]|\[\[:")


def _patterns(value: Any) -> Iterator[str]:  # noqa: ANN401 - any JSON value
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "pattern" and isinstance(item, str):
                yield item
            else:
                yield from _patterns(item)
    elif isinstance(value, list):
        for item in value:
            yield from _patterns(item)


def _check_patterns() -> list[str]:
    """Return a problem for each pattern outside the syntax RE2 and ECMAScript share."""
    problems = []
    for path in [*scenario_files(), *sorted(expand.EXAMPLE_EXPANDED.glob("*.json"))]:
        for pattern in _patterns(load_json(path)):
            if FOREIGN_PATTERN.search(pattern):
                problems.append(
                    f"{path.relative_to(ROOT)}: pattern {pattern!r} uses syntax RE2 and ECMAScript "
                    "don't share (write a case-insensitive match as [Aa], not (?i))"
                )
    return problems


def check() -> list[str]:
    """Return every problem with the scenarios, the manifest and the backlog."""
    problems = _check_fixtures()
    try:
        problems.extend(expand.drift())
    except expand.ExpandError as error:
        return [*problems, str(error)]
    checker = Checker()
    for path in scenario_files():
        checker.check_file(path)
    for path in sorted(expand.EXAMPLE_EXPANDED.glob("*.json")):
        checker.check_example(path)
    problems.extend(checker.problems)
    unused = checker.allowed - checker.allow_used - checker.allow_passing
    problems.extend(f"scenarios/overlay-allow.json: {key} isn't used" for key in sorted(unused))
    manifest = build_manifest()
    if load_json(MANIFEST) != manifest:
        problems.append(
            "scenarios/manifest.json is out of date; run `python tools/scenarios.py expand`"
        )
    problems.extend(_check_conditions(manifest))
    problems.extend(_check_patterns())
    problems.extend(_check_bodies())
    problems.extend(_check_backlog({entry["id"] for entry in manifest["scenarios"]}))
    return problems


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["expand", "manifest", "check"])
    args = parser.parse_args(argv)
    if args.command == "expand":
        expand.write_all()
        write_json(MANIFEST, build_manifest())
        return 0
    if args.command == "manifest":
        write_json(MANIFEST, build_manifest())
        return 0
    problems = check()
    for problem in problems:
        print(problem, file=sys.stderr)  # noqa: T201
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
