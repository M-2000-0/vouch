import time
import unittest

import vouch
from vouch import intersection, this, tuple_to_userset, union


def reference_check(rows, user, relation, obj, depth=0):
    """Deliberately slow, unindexed evaluator used only for spot-checks.

    Handles `this` tuples plus userset subjects; no union/intersection/tupleset
    rules, so it is only used on direct-tuple relations.
    """
    if depth > 8:
        return False
    otype, oid = obj
    for row in rows:
        if row[:3] != (otype, oid, relation):
            continue
        subject = row[3]
        if len(subject) == 2:
            if subject[0] == "user" and subject[1] == user:
                return True
        elif reference_check(rows, user, subject[2], (subject[0], subject[1]), depth + 1):
            return True
    return False


class DirectTests(unittest.TestCase):
    def setUp(self):
        self.store = vouch.Store()
        self.store.define("document", "viewer", union("this", "editor", "owner"))
        self.store.write("document:report", "viewer", "user:ana")

    def test_direct_grant(self):
        self.assertTrue(self.store.check("ana", "viewer", "document:report"))

    def test_direct_deny_for_other_user(self):
        self.assertFalse(self.store.check("bob", "viewer", "document:report"))

    def test_relation_without_config_falls_back_to_this(self):
        self.store.write("document:report", "editor", "user:ana")
        self.assertTrue(self.store.check("ana", "editor", "document:report"))

    def test_len_and_tuples(self):
        self.assertEqual(len(self.store), 1)
        self.assertEqual(
            self.store.tuples[0], ("document", "report", "viewer", ("user", "ana"))
        )


class UnionTests(unittest.TestCase):
    def setUp(self):
        self.store = vouch.Store()
        self.store.define("document", "viewer", union("this", "editor", "owner"))
        self.store.write("document:report", "editor", "user:ana")
        self.store.write("document:report", "owner", "user:bob")

    def test_union_via_computed_relation(self):
        self.assertTrue(self.store.check("ana", "viewer", "document:report"))
        self.assertTrue(self.store.check("bob", "viewer", "document:report"))
        self.assertFalse(self.store.check("cleo", "viewer", "document:report"))

    def test_union_child_that_is_a_node(self):
        self.store.define("document", "read", union(this, union("editor", "owner")))
        self.assertTrue(self.store.check("ana", "read", "document:report"))


class IntersectionTests(unittest.TestCase):
    def setUp(self):
        self.store = vouch.Store()
        self.store.define("document", "publish", intersection("editor", "approver"))
        self.store.write("document:report", "editor", "user:ana")
        self.store.write("document:report", "approver", "user:ana")
        self.store.write("document:report", "editor", "user:bob")

    def test_intersection_requires_both(self):
        self.assertTrue(self.store.check("ana", "publish", "document:report"))
        self.assertFalse(self.store.check("bob", "publish", "document:report"))


class GroupTests(unittest.TestCase):
    def setUp(self):
        self.store = vouch.Store()
        self.store.define("document", "viewer", union("this", "member_of_doc"))
        self.store.define("group", "member", this)
        # ana -> eng -> platform -> all (two levels of userset indirection)
        self.store.write("group:eng", "member", "user:ana")
        self.store.write("group:platform", "member", "group:eng#member")
        self.store.write("group:all", "member", "group:platform#member")
        self.store.write("document:report", "viewer", "group:all#member")

    def test_group_nesting_two_levels(self):
        self.assertTrue(self.store.check("ana", "viewer", "document:report"))

    def test_group_nesting_denies_outsider(self):
        self.assertFalse(self.store.check("bob", "viewer", "document:report"))

    def test_userset_subject_parse(self):
        self.assertEqual(
            vouch.parse_tuple("document:report#viewer@group:eng#member"),
            ("document", "report", "viewer", ("group", "eng", "member")),
        )


class ParentTraversalTests(unittest.TestCase):
    def setUp(self):
        self.store = vouch.Store()
        self.store.define("folder", "viewer", union("this", tuple_to_userset("parent", "viewer")))
        self.store.define("document", "viewer", union("this", tuple_to_userset("parent", "viewer")))
        self.store.write("folder:quarter", "viewer", "user:ana")
        self.store.write("folder:q3", "parent", "folder:quarter")
        self.store.write("document:q3report", "parent", "folder:q3")

    def test_parent_folder_traversal(self):
        self.assertTrue(self.store.check("ana", "viewer", "document:q3report"))
        self.assertFalse(self.store.check("bob", "viewer", "document:q3report"))

    def test_direct_document_grant_still_works(self):
        self.store.write("document:q3report", "viewer", "user:bob")
        self.assertTrue(self.store.check("bob", "viewer", "document:q3report"))


class CycleTests(unittest.TestCase):
    def test_group_cycle_terminates_and_denies(self):
        store = vouch.Store()
        store.define("group", "member", this)
        store.write("group:eng", "member", "group:platform#member")
        store.write("group:platform", "member", "group:eng#member")
        start = time.perf_counter()
        self.assertFalse(store.check("ana", "member", "group:eng"))
        self.assertLess(time.perf_counter() - start, 1.0)

    def test_self_cycle_denies(self):
        store = vouch.Store()
        store.define("document", "viewer", union(this, tuple_to_userset("parent", "viewer")))
        store.write("document:report", "parent", "document:report")
        self.assertFalse(store.check("ana", "viewer", "document:report"))

    def test_depth_limit_denies_deep_chain_and_can_be_raised(self):
        def build(max_depth):
            store = vouch.Store(max_depth=max_depth)
            store.define("folder", "viewer", union(this, tuple_to_userset("parent", "viewer")))
            store.write("folder:f0", "viewer", "user:ana")
            for i in range(30):
                store.write(f"folder:f{i + 1}", "parent", f"folder:f{i}")
            return store

        self.assertFalse(build(10).check("ana", "viewer", "folder:f30"))
        self.assertTrue(build(100).check("ana", "viewer", "folder:f30"))


class MissingTests(unittest.TestCase):
    def setUp(self):
        self.store = vouch.Store()
        self.store.define("document", "viewer", union("this", "editor"))
        self.store.write("document:report", "viewer", "user:ana")

    def test_nonexistent_object_denies(self):
        self.assertFalse(self.store.check("ana", "viewer", "document:no_such_doc"))
        self.assertEqual(self.store.expand("ana", "viewer", "document:no_such_doc")[0][:5], "deny:")

    def test_nonexistent_user_denies(self):
        self.assertFalse(self.store.check("ghost", "viewer", "document:report"))

    def test_bad_input_raises(self):
        with self.assertRaises(ValueError):
            self.store.check("ana", "viewer", "document")
        with self.assertRaises(ValueError):
            vouch.parse_tuple("document:report#viewer")


class ExpandTests(unittest.TestCase):
    def setUp(self):
        self.store = vouch.Store()
        self.store.define("folder", "viewer", union(this, tuple_to_userset("parent", "viewer")))
        self.store.define("document", "viewer", union("this", "editor", "owner"))
        self.store.write("document:report", "editor", "user:ana")
        self.store.write("folder:q3", "viewer", "user:ana")
        self.store.write("document:q3report", "parent", "folder:q3")
        self.store.define("document", "read", union(this, tuple_to_userset("parent", "viewer")))

    def test_expand_grant_shows_hops(self):
        lines = self.store.expand("ana", "read", "document:q3report")
        self.assertTrue(lines[0].startswith("grant:"))
        blob = "\n".join(lines)
        self.assertIn("document:q3report#read", blob)
        self.assertIn("parent->folder:q3", blob)
        self.assertIn("folder:q3#viewer", blob)

    def test_expand_denial_explains_itself(self):
        lines = self.store.expand("bob", "viewer", "document:report")
        self.assertTrue(lines[0].startswith("deny:"))
        self.assertEqual(lines[1].split()[0], "[deny]")

    def test_expand_union_path(self):
        lines = self.store.expand("ana", "viewer", "document:report")
        blob = "\n".join(lines)
        self.assertIn("document:report#editor", blob)
        self.assertIn("direct tuple user:ana", blob)


class BenchmarkTests(unittest.TestCase):
    def test_benchmark_100k_tuples_200_checks(self):
        store = vouch.Store()
        store.define("document", "viewer", union("this", "editor"))

        start = time.perf_counter()
        for d in range(10_000):
            doc = f"document:doc{d}"
            for k in range(10):
                store.write(doc, "viewer", f"user:u{d % 1000}_{k}")
        self.assertEqual(len(store), 100_000)

        expected = []
        for i in range(200):
            d = (i * 37) % 10_000
            if i % 2 == 0:
                user = f"u{d % 1000}_{i % 10}"
                expected.append(True)
            else:
                user = f"nobody{i}"
                expected.append(False)
            got = store.check(user, "viewer", f"document:doc{d}")
            self.assertEqual(got, expected[-1], f"mismatch for {user} on doc{d}")
        elapsed = time.perf_counter() - start

        # Independent spot-checks against the slow, unindexed reference evaluator.
        rows = store.tuples
        for i in range(0, 200, 20):
            d = (i * 37) % 10_000
            user = f"u{d % 1000}_{i % 10}"
            self.assertEqual(
                store.check(user, "viewer", f"document:doc{d}"),
                reference_check(rows, user, "viewer", ("document", f"doc{d}")),
            )

        self.assertLess(elapsed, 5.0)
        print(f"\nbenchmark: 100000 tuples + 200 checks in {elapsed:.3f}s")


if __name__ == "__main__":
    unittest.main()
