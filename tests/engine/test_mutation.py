import tempfile
import unittest
from pathlib import Path

from engine.frozen import load_suite
from engine.mutation import (
    Mutation,
    MutationError,
    apply_mutation,
    load_mutations,
    run_mutations,
)

REPO = Path(__file__).resolve().parents[2]


class MutationRunnerTest(unittest.TestCase):
    def setUp(self):
        self.suite = load_suite(REPO / "tests/frozen/specd.cli@5")
        self.source = REPO / "legacy/specd/specd.py"
        self.file = REPO / "mutations/specd.yaml"

    def test_live_mutation_file_is_valid(self):
        mutations = load_mutations(self.file)
        self.assertGreaterEqual(len(mutations), 8)
        self.assertEqual(len({mutation.id for mutation in mutations}), len(mutations))

    def test_kills_a_behavior_change(self):
        mutation = next(item for item in load_mutations(self.file) if item.id == "block-prefix")
        data = run_mutations(self.source, self.suite, [mutation], root=REPO)
        self.assertEqual(data["killed"], 1)
        self.assertEqual(data["mutation_score"], 1.0)
        self.assertIn("TR-0003", data["results"][0]["failing"])

    def test_survives_a_neutral_change(self):
        mutation = Mutation(
            id="neutral-comment",
            file="legacy/specd/specd.py",
            find="def canon(recs):",
            replace="def canon(recs):  # neutral",
            count=1,
        )
        data = run_mutations(self.source, self.suite, [mutation], root=REPO)
        self.assertEqual(data["killed"], 0)
        self.assertEqual(data["mutation_score"], 0.0)

    def test_apply_rejects_the_wrong_occurrence_count(self):
        mutation = Mutation(
            id="missing",
            file="legacy/specd/specd.py",
            find="this string is not in the source",
            replace="anything",
            count=1,
        )
        with self.assertRaises(MutationError):
            apply_mutation(self.source.read_text(encoding="utf-8"), mutation)

    def test_duplicate_ids_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mutations.yaml"
            path.write_text(
                "- id: same\n  file: x.py\n  find: a\n  replace: b\n"
                "- id: same\n  file: x.py\n  find: a\n  replace: c\n",
                encoding="utf-8",
            )
            with self.assertRaises(MutationError):
                load_mutations(path)


if __name__ == "__main__":
    unittest.main()
