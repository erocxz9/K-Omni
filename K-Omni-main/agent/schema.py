"""Strict, dependency-free validation of tool-call arguments."""
from typing import Any

_BAD = object()


def _coerce(kind: str, value: Any) -> Any:
    if kind == "string":
        return value if isinstance(value, str) else _BAD
    if kind == "integer":
        if isinstance(value, bool):
            return _BAD
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, str) and value.strip().lstrip("-").isdigit():
            return int(value.strip())
        return _BAD
    if kind == "boolean":
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.lower() in ("true", "false"):
            return value.lower() == "true"
        return _BAD
    return _BAD


def validate_args(schema: dict[str, Any], args: Any) -> tuple[dict[str, Any], list[str]]:
    """Return (cleaned_args, errors). Small models often send '5' for 5; that is coerced."""
    if not isinstance(args, dict):
        return {}, ["arguments must be a JSON object"]
    props: dict[str, Any] = schema.get("properties", {})
    errors: list[str] = []
    clean: dict[str, Any] = {}
    for key in args:
        if key not in props:
            errors.append(f"unknown argument '{key}' (allowed: {', '.join(props)})")
    for key in schema.get("required", []):
        if args.get(key) is None:
            errors.append(f"missing required argument '{key}'")
    for key, value in args.items():
        if key not in props or value is None:
            continue
        coerced = _coerce(props[key]["type"], value)
        if coerced is _BAD:
            errors.append(f"argument '{key}' must be of type {props[key]['type']}")
        else:
            clean[key] = coerced
    return clean, errors
