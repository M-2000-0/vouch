# vouch

[![CI](https://github.com/M-2000-0/vouch/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/M-2000-0/vouch/actions/workflows/ci.yml)

Python 3.12 · ~310 lines of source · standard library only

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
- Rewrites per relation: `this`, `union`, `intersection`, and `tuple_to_userset` for parent traversal. They are data, composed from four node types, so adding a relation to a schema never means adding a branch to the evaluator.
- `check` walks the graph with cycle detection and a depth limit; `expand` returns the proof path so a denial can explain itself. The trace is emitted as evaluation happens and the verdict is written back into its own line when the branch finishes, so the output reads as the nesting that actually occurred:

  ```
deny: bob lacks viewer on document:report
[deny] document:report#viewer
[deny]   group:eng#member
[deny]   document:report#editor
[deny]     document:report#editor  no tuples
[deny]     document:report#owner
[deny]       document:report#owner  no tuples
  ```

- Results are memoized per check and a relation already on the current path is denied rather than re-entered: one pass is O(edges) instead of exponential, and a malformed data set terminates.
- In-memory store with an index on `(type, id, relation)` so a check never scans the whole tuple set.

## Scope

In-memory only. No persistence, no API server, no consistency tokens.

## Tests

```sh
python -m unittest discover -s tests -v
```

22 tests: direct, union, intersection, two-level group nesting, parent folders, cycles terminate and deny, depth limits, and a 100k-tuple benchmark with spot-checks against a slow reference evaluator.

Status: passing — 22 tests on CI ([run history](https://github.com/M-2000-0/vouch/actions)).

---

Part of a ten-repo systems portfolio — [M-2000-0](https://github.com/M-2000-0). MIT licensed.
