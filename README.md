# vouch

Zanzibar-style relationship-based authorization: `check(user, relation, object)` over a graph, not a table of roles.

**The failure it prevents:** authorization logic smeared across endpoints, where "can Ana read this doc" is answered by three ad-hoc queries with subtly different semantics. Here every answer comes from one evaluator and one tuple store.

## Quickstart

```python
from vouch import Store, union

store = Store()
store.define("document", "viewer", union("this", "editor"))
store.write("document:report", "viewer", "user:ana")

assert store.check("ana", "viewer", "document:report")
print(store.expand("ana", "viewer", "document:report"))
```

## Design

- Relation tuples: `document:report#viewer@user:ana`, `group:eng#member@group:platform#member` (userset references), and `document:report#parent@folder:q3`.
- Rewrites per relation: `this`, `union`, `intersection`, and `tuple_to_userset` for parent traversal.
- `check` walks the graph with cycle detection and a depth limit; `expand` returns the proof path so a denial can explain itself.
- In-memory store with an index on `(type, id, relation)` so a check never scans the whole tuple set.

## Scope

In-memory only. No persistence, no API server, no consistency tokens.

## Tests

```sh
python -m unittest discover -s tests -v
```

22 tests: direct, union, intersection, two-level group nesting, parent folders, cycles terminate and deny, depth limits, and a 100k-tuple benchmark with spot-checks against a slow reference evaluator.

Status: working, tests passing.
