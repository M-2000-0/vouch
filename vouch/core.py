"""Zanzibar-style relationship-based authorization: tuples, rewrite rules, one evaluator.

Tuple form: (object_type, object_id, relation, subject) where subject is either
("user", id) or a userset (object_type, object_id, relation).

Rewrite rules live in one place per (type, relation) and are composed from:
  this                                   direct tuples on (object, relation)
  union(*children)                       any child grants
  intersection(*children)                every child grants
  tuple_to_userset(tupleset, computed)   walk tupleset subjects, evaluate computed there

Children of union/intersection are relation names on the same object (strings),
or nested nodes. The string "this" is the keyword for direct tuples.
"""

from __future__ import annotations

__all__ = [
    "Store",
    "This",
    "Union",
    "Intersection",
    "TupleToUserset",
    "this",
    "union",
    "intersection",
    "tuple_to_userset",
    "parse_object",
    "parse_subject",
    "parse_tuple",
]

MAX_DEPTH = 25


# --------------------------------------------------------------------------- rules


class This:
    """Direct tuples stored on (object, relation)."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "this"


this = This()


class Union:
    __slots__ = ("children",)

    def __init__(self, *children: object) -> None:
        self.children = tuple(children)

    def __repr__(self) -> str:
        return "union(" + ", ".join(map(repr, self.children)) + ")"


class Intersection:
    __slots__ = ("children",)

    def __init__(self, *children: object) -> None:
        self.children = tuple(children)

    def __repr__(self) -> str:
        return "intersection(" + ", ".join(map(repr, self.children)) + ")"


class TupleToUserset:
    __slots__ = ("tupleset_relation", "computed_relation")

    def __init__(self, tupleset_relation: str, computed_relation: str) -> None:
        self.tupleset_relation = tupleset_relation
        self.computed_relation = computed_relation

    def __repr__(self) -> str:
        return f"tuple_to_userset({self.tupleset_relation}, {self.computed_relation})"


def union(*children: object) -> Union:
    return Union(*children)


def intersection(*children: object) -> Intersection:
    return Intersection(*children)


def tuple_to_userset(tupleset_relation: str, computed_relation: str) -> TupleToUserset:
    return TupleToUserset(tupleset_relation, computed_relation)


# ------------------------------------------------------------------------ parsing


def parse_object(obj) -> tuple[str, str]:
    """'document:report' or ('document', 'report') -> ('document', 'report')."""
    if isinstance(obj, str):
        otype, sep, oid = obj.partition(":")
        if not sep or not otype or not oid:
            raise ValueError(f"object must look like 'type:id', got {obj!r}")
        return otype, oid
    if len(obj) == 2:
        return obj[0], obj[1]
    raise ValueError(f"object must be 'type:id' or a 2-tuple, got {obj!r}")


def parse_subject(subject) -> tuple[str, ...]:
    """'user:ana' / 'ana' -> 2-tuple; 'group:eng#member' / 3-tuple -> userset."""
    if isinstance(subject, str):
        if "#" in subject:
            head, _, relation = subject.partition("#")
            otype, oid = parse_object(head)
            if not relation:
                raise ValueError(f"userset needs a relation, got {subject!r}")
            return otype, oid, relation
        if ":" in subject:
            otype, oid = parse_object(subject)
            return otype, oid
        return "user", subject
    if len(subject) == 2:
        return subject[0], subject[1]
    if len(subject) == 3:
        return subject[0], subject[1], subject[2]
    raise ValueError(f"subject must be a user or userset, got {subject!r}")


def parse_tuple(text: str) -> tuple[str, str, str, tuple[str, ...]]:
    """'document:report#viewer@group:eng#member' -> (type, id, relation, subject)."""
    obj_part, sep, subj_part = text.partition("@")
    if not sep or not subj_part:
        raise ValueError(f"tuple must look like 'type:id#relation@subject', got {text!r}")
    head, sep2, relation = obj_part.partition("#")
    if not sep2 or not relation:
        raise ValueError(f"tuple is missing '#relation', got {text!r}")
    otype, oid = parse_object(head)
    return otype, oid, relation, parse_subject(subj_part)


def _user_id(user) -> str:
    if isinstance(user, str):
        if user.startswith("user:"):
            return user[5:]
        if ":" in user:
            raise ValueError(f"user must be a bare id or 'user:id', got {user!r}")
        return user
    if len(user) == 2 and user[0] == "user":
        return user[1]
    raise ValueError(f"user must be a user subject, got {user!r}")


def _fmt_subject(subject: tuple[str, ...]) -> str:
    if len(subject) == 2:
        return f"{subject[0]}:{subject[1]}"
    return f"{subject[0]}:{subject[1]}#{subject[2]}"


class _Ctx:
    """Per-check evaluation state: memo, in-progress path (cycle set), optional trace."""

    __slots__ = ("user", "in_progress", "memo", "trace")

    def __init__(self, user: str, trace: bool) -> None:
        self.user = user
        self.in_progress: set[tuple[tuple[str, str], str]] = set()
        self.memo: dict[tuple[tuple[str, str], str], bool] = {}
        self.trace: list[str] | None = [] if trace else None


# ------------------------------------------------------------------------- store


class Store:
    """In-memory tuple store with an index on (type, id, relation)."""

    def __init__(self, max_depth: int = MAX_DEPTH) -> None:
        self.max_depth = max_depth
        self._tuples: list[tuple[str, str, str, tuple[str, ...]]] = []
        self._index: dict[tuple[str, str, str], list[tuple[str, ...]]] = {}
        self._config: dict[tuple[str, str], object] = {}

    # -- writes

    def define(self, object_type: str, relation: str, rewrite: object) -> "Store":
        self._config[(object_type, relation)] = rewrite
        return self

    def write(self, obj, relation: str, subject) -> "Store":
        otype, oid = parse_object(obj)
        subj = parse_subject(subject)
        self._tuples.append((otype, oid, relation, subj))
        self._index.setdefault((otype, oid, relation), []).append(subj)
        return self

    def write_many(self, rows) -> "Store":
        for row in rows:
            if isinstance(row, str):
                self.write(*parse_tuple(row))
            else:
                self.write(*row)
        return self

    @property
    def tuples(self) -> tuple[tuple[str, str, str, tuple[str, ...]], ...]:
        return tuple(self._tuples)

    def __len__(self) -> int:
        return len(self._tuples)

    # -- public reads

    def check(self, user, relation: str, obj) -> bool:
        return self._run(user, relation, obj, trace=False)[0]

    def expand(self, user, relation: str, obj) -> list[str]:
        """Human-readable proof path (evaluated in order, parents before children)."""
        otype, oid = parse_object(obj)
        ok, lines = self._run(user, relation, obj, trace=True)
        verdict = "grant" if ok else "deny"
        header = f"{verdict}: {_user_id(user)} {'has' if ok else 'lacks'} {relation} on {otype}:{oid}"
        return [header] + lines

    # -- evaluation

    def _run(self, user, relation: str, obj, trace: bool):
        otype, oid = parse_object(obj)
        ctx = _Ctx(_user_id(user), trace)
        ok = self._eval(otype, oid, relation, 0, ctx)
        return ok, ctx.trace or []

    def _rule(self, otype: str, relation: str) -> object:
        return self._config.get((otype, relation), this)

    def _emit(self, ctx: _Ctx, ok: bool, otype: str, oid: str, relation: str, note: str, depth: int):
        if ctx.trace is None:
            return None
        tag = "grant" if ok else "deny"
        line = f"[{tag}] {'  ' * depth}{otype}:{oid}#{relation}"
        if note:
            line = f"{line}  {note}"
        ctx.trace.append(line)
        return len(ctx.trace) - 1

    def _eval(self, otype: str, oid: str, relation: str, depth: int, ctx: _Ctx) -> bool:
        key = ((otype, oid), relation)
        if key in ctx.memo:
            self._emit(ctx, ctx.memo[key], otype, oid, relation, "(memoized)", depth)
            return ctx.memo[key]
        if key in ctx.in_progress:
            self._emit(ctx, False, otype, oid, relation, "(cycle: already on path, denied)", depth)
            return False
        if depth > self.max_depth:
            self._emit(ctx, False, otype, oid, relation,
                       f"(depth limit {self.max_depth} reached, denied)", depth)
            return False
        slot = self._emit(ctx, False, otype, oid, relation, "", depth)
        ctx.in_progress.add(key)
        try:
            ok = self._apply(self._rule(otype, relation), otype, oid, relation, depth, ctx)
        finally:
            ctx.in_progress.discard(key)
        ctx.memo[key] = ok
        if slot is not None:
            tag = "grant" if ok else "deny"
            ctx.trace[slot] = f"[{tag}] {'  ' * depth}{otype}:{oid}#{relation}"
        return ok

    def _apply(self, node: object, otype: str, oid: str, relation: str, depth: int, ctx: _Ctx) -> bool:
        if isinstance(node, This) or (isinstance(node, str) and node == "this"):
            return self._direct(otype, oid, relation, depth, ctx)
        if isinstance(node, Union):
            return any(self._child(c, otype, oid, relation, depth, ctx) for c in node.children)
        if isinstance(node, Intersection):
            return all(self._child(c, otype, oid, relation, depth, ctx) for c in node.children)
        if isinstance(node, TupleToUserset):
            return self._tuple_to_userset(node, otype, oid, depth, ctx)
        raise TypeError(f"unrecognized rewrite rule: {node!r}")

    def _child(self, child: object, otype: str, oid: str, relation: str, depth: int, ctx: _Ctx) -> bool:
        if isinstance(child, str) and child != "this":
            return self._eval(otype, oid, child, depth + 1, ctx)
        return self._apply(child, otype, oid, relation, depth, ctx)

    def _direct(self, otype: str, oid: str, relation: str, depth: int, ctx: _Ctx) -> bool:
        subjects = self._index.get((otype, oid, relation))
        if not subjects:
            self._emit(ctx, False, otype, oid, relation, "no tuples", depth + 1)
            return False
        for subject in subjects:
            if len(subject) == 2:
                if subject[0] == "user" and subject[1] == ctx.user:
                    self._emit(ctx, True, otype, oid, relation,
                               f"direct tuple user:{ctx.user}", depth + 1)
                    return True
            elif self._eval(subject[0], subject[1], subject[2], depth + 1, ctx):
                self._emit(ctx, True, otype, oid, relation,
                           f"userset {_fmt_subject(subject)}", depth + 1)
                return True
        return False

    def _tuple_to_userset(self, node: TupleToUserset, otype: str, oid: str, depth: int, ctx: _Ctx) -> bool:
        for subject in self._index.get((otype, oid, node.tupleset_relation), ()):
            stype, sid = subject[0], subject[1]
            if self._eval(stype, sid, node.computed_relation, depth + 1, ctx):
                self._emit(ctx, True, otype, oid, node.computed_relation,
                           f"via {node.tupleset_relation}->{stype}:{sid}", depth + 1)
                return True
        return False
