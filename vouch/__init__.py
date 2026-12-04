"""Zanzibar-style relationship-based authorization (in-memory, stdlib only)."""

from .core import (
    MAX_DEPTH,
    Intersection,
    Store,
    This,
    TupleToUserset,
    Union,
    intersection,
    parse_object,
    parse_subject,
    parse_tuple,
    this,
    tuple_to_userset,
    union,
)

__all__ = [
    "MAX_DEPTH",
    "Intersection",
    "Store",
    "This",
    "TupleToUserset",
    "Union",
    "intersection",
    "parse_object",
    "parse_subject",
    "parse_tuple",
    "this",
    "tuple_to_userset",
    "union",
]
