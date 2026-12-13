"""Utilitários internos de tipagem estrita (pyright strict) para JSON/YAML e SQL parametrizado."""

import json
from typing import Any, LiteralString, cast

from psycopg import sql


def empty_str_dict() -> dict[str, Any]:
    """Fábrica tipada para dataclass field(default_factory=...)."""
    return {}


def empty_str_list() -> list[str]:
    """Fábrica tipada para list[str]."""
    return []


def empty_str_int_dict() -> dict[str, int]:
    """Fábrica tipada para dict[str, int]."""
    return {}


def as_str_dict(value: object) -> dict[str, Any]:
    """Converte dict JSON/YAML ou string JSON em dict[str, Any] sem Unknown no pyright."""
    if isinstance(value, dict):
        typed = cast(dict[object, Any], value)
        return {str(k): v for k, v in typed.items()}
    if isinstance(value, str) and value.strip():
        loaded: Any = json.loads(value)
        if isinstance(loaded, dict):
            typed_loaded = cast(dict[object, Any], loaded)
            return {str(k): v for k, v in typed_loaded.items()}
    return {}


def as_obj_list(value: object) -> list[Any]:
    """Converte lista JSON/YAML em list[Any] sem Unknown no pyright."""
    if isinstance(value, list):
        return list(cast(list[Any], value))
    return []


def trusted_sql(query: str) -> sql.SQL:
    """Encapsula query SQL com cláusulas controladas internamente e valores parametrizados."""
    return sql.SQL(cast(LiteralString, query))
