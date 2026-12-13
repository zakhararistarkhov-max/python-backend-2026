import os
import tempfile
import unittest
from pathlib import Path

from isolation_lab.journal import Journal

HAS_DERBY = all(
    os.environ.get(name) and Path(os.environ[name]).is_file()
    for name in ("DERBY_JAR", "DERBY_SHARED_JAR")
)


@unittest.skipUnless(HAS_DERBY, "needs Derby jars (run inside the container)")
class DerbyPhantomsTest(unittest.TestCase):
    def run_scenario(self, isolation):
        from isolation_lab.derby_phantoms import run_scenario, start_jvm

        start_jvm()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "derby.jsonl"
            with Journal(path) as journal:
                run_scenario(journal, isolation)
            return Journal.load(path)

    def test_repeatable_read_sees_committed_insert(self):
        events = self.run_scenario("REPEATABLE READ")
        reads = [e["value"] for e in events if e["tx"] == "T1" and e["step"].startswith("read")]
        self.assertEqual(reads, [1, 2])
        self.assertFalse(any(e["step"] in ("insert blocked", "error") for e in events))
        self.assertEqual([e["value"] for e in events if e["step"] == "verify committed"], [2])

    def test_serializable_blocks_insert_until_reader_commits(self):
        events = self.run_scenario("SERIALIZABLE")
        reads = [e["value"] for e in events if e["tx"] == "T1" and e["step"].startswith("read")]
        self.assertEqual(reads, [1, 1])
        self.assertEqual([e["value"] for e in events if e["step"] == "insert blocked"], ["40XL1"])
        steps = [(e["tx"], e["step"]) for e in events]
        self.assertLess(steps.index(("T2", "rollback")), steps.index(("T1", "read count again")))
        self.assertLess(steps.index(("T1", "commit")), steps.index(("T2", "retry insert")))
        self.assertLess(steps.index(("T2", "retry insert")), steps.index(("T2", "commit")))
        self.assertEqual([e["value"] for e in events if e["step"] == "verify committed"], [2])


if __name__ == "__main__":
    unittest.main()
