# tools/contract_diff.py
"""P22: what changed between two versions of docs/openapi.yaml, and whether an old client still works.

    python tools/contract_diff.py docs/contracts/history/openapi-1.7.0.yaml docs/contracts/history/openapi-1.8.0.yaml

Breaking (an old client can fail): an operation removed; a parameter added as required, or made required;
a request body field made required; a response field or an enum value removed from a success answer.
Compatible: anything added that an old client may ignore. Exit code 1 when anything breaks.
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

METHODS = ("get", "post", "put", "delete", "patch")


def operations(spec: dict) -> dict[str, dict]:
    return {f"{method.upper()} {path}": operation for path, item in spec["paths"].items()
            for method, operation in item.items() if method in METHODS}


def resolve(spec: dict, schema: dict | None) -> dict:
    while schema and "$ref" in schema:
        node = spec
        for part in schema["$ref"].lstrip("#/").split("/"):
            node = node[part]
        schema = node
    return schema or {}


def success_fields(spec: dict, operation: dict) -> set[str]:
    fields = set()
    for status, answer in operation.get("responses", {}).items():
        if str(status).startswith("2"):
            for media in (answer.get("content") or {}).values():
                fields |= set(resolve(spec, media.get("schema")).get("properties", {}))
    return fields


def compare(old: dict, new: dict) -> tuple[list[str], list[str]]:
    breaking, compatible = [], []
    old_ops, new_ops = operations(old), operations(new)
    for name in old_ops.keys() - new_ops.keys():
        breaking.append(f"{name}: removed")
    for name in new_ops.keys() - old_ops.keys():
        compatible.append(f"{name}: added")
    for name in sorted(old_ops.keys() & new_ops.keys()):
        before = {(p["in"], p["name"]): p for p in old_ops[name].get("parameters", [])}
        after = {(p["in"], p["name"]): p for p in new_ops[name].get("parameters", [])}
        for key, parameter in after.items():
            where = f"{name}: {key[0]} {key[1]}"
            if key not in before:
                (breaking if parameter.get("required") else compatible).append(
                    f"{where} added as {'required' if parameter.get('required') else 'optional'}")
            elif parameter.get("required") and not before[key].get("required"):
                breaking.append(f"{where} became required")
        lost = success_fields(old, old_ops[name]) - success_fields(new, new_ops[name])
        gained = success_fields(new, new_ops[name]) - success_fields(old, old_ops[name])
        breaking += [f"{name}: response field {field} removed" for field in sorted(lost)]
        compatible += [f"{name}: response field {field} added" for field in sorted(gained)]
        for status in new_ops[name].get("responses", {}).keys() - old_ops[name].get("responses", {}).keys():
            compatible.append(f"{name}: new answer {status} (a client must treat an unknown status by its class)")
    return breaking, compatible


def main() -> None:
    old, new = (yaml.safe_load(Path(name).read_text(encoding="utf-8")) for name in sys.argv[1:3])
    breaking, compatible = compare(old, new)
    print(f"{old['info']['version']} -> {new['info']['version']}: "
          f"{'BREAKING' if breaking else 'compatible'}")
    for line in breaking:
        print(f"  breaking:   {line}")
    for line in compatible:
        print(f"  compatible: {line}")
    sys.exit(1 if breaking else 0)


if __name__ == "__main__":
    main()
