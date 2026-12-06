"""Validate the example scenarios in examples/ (plan sections 2.15 and 2.17)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.common import ROOT, load_json

EXAMPLES = ROOT / "examples"
# Every example of plan section 2.17 that calls the API. verify_webhook and testing don't: they run
# without a server.
RUNNABLE = (
    "quickstart",
    "get_account",
    "perform_search",
    "start_and_wait",
    "get_search",
    "delete_search",
    "list_searches",
    "iterate_searches",
    "idempotency_key",
    "custom_http_client",
    "handle_errors",
    "safe_resend",
    "retry_loop",
    "rate_limits",
    "timeouts_and_cancellation",
    "wait_timeout",
    "queue_job",
    "serverless",
    "bulk_search",
)


def check() -> list[str]:
    """Return every problem with the example scenarios."""
    import jsonschema  # noqa: PLC0415 - a locked dev dependency
    import referencing  # noqa: PLC0415
    import referencing.jsonschema  # noqa: PLC0415

    problems: list[str] = []
    example_schema = load_json(EXAMPLES / "example.schema.json")
    scenario_schema = load_json(ROOT / "scenarios" / "schema" / "scenario.schema.json")
    registry: Any = referencing.Registry().with_resources(
        [
            (
                schema["$id"],
                referencing.Resource.from_contents(
                    schema, default_specification=referencing.jsonschema.DRAFT202012
                ),
            )
            for schema in (example_schema, scenario_schema)
        ]
    )
    jsonschema.Draft202012Validator.check_schema(example_schema)
    validator = jsonschema.Draft202012Validator(example_schema, registry=registry)
    names = set()
    for path in sorted(EXAMPLES.glob("*.json")):
        if path.name.endswith(".schema.json"):
            continue
        document = load_json(path)
        for error in validator.iter_errors(document):
            problems.append(  # noqa: PERF401 - a loop reads clearer here
                f"examples/{path.name}: {'/'.join(map(str, error.absolute_path))}: "
                f"{error.message[:200]}"
            )
        if document.get("name") != path.stem:
            problems.append(f"examples/{path.name}: name must be {path.stem}")
        names.add(path.stem)
    problems.extend(f"examples/{name}.json is missing" for name in RUNNABLE if name not in names)
    problems.extend(
        f"examples/{name}.json isn't a runnable example of plan section 2.17"
        for name in sorted(names - set(RUNNABLE))
    )
    return problems


if __name__ == "__main__":
    found = check()
    for problem in found:
        print(problem, file=sys.stderr)  # noqa: T201
    sys.exit(1 if found else 0)
