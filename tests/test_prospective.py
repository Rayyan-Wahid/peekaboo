import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('prospective',
    Path(__file__).resolve().parents[1] / 'scripts/evaluate-prospective.py')
evaluation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluation)


class ProspectiveTests(unittest.TestCase):
    def test_reject_old_visit_session_and_time(self):
        protocol = dict(excluded_visit_ids=['old'], excluded_session_ids=['old-session'],
                        frozen_utc='2026-11-13T00:00:00+00:00')
        row = dict(visit_id='new', session_id='new-session', started_utc='2026-11-13T01:00:00+00:00')
        evaluation.validate_new_visit(row, protocol)
        for change in ({'visit_id': 'old'}, {'session_id': 'old-session'},
                       {'started_utc': '2026-11-12T23:00:00+00:00'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                evaluation.validate_new_visit(dict(row, **change), protocol)

    def test_paired_counts_do_not_reward_unscored_predictions(self):
        left = dict(visits=[dict(visit_id='a', result={}, correct=False),
                            dict(visit_id='b', result={}, correct=True), dict(visit_id='c')])
        right = dict(visits=[dict(visit_id='a', result={}, correct=True),
                             dict(visit_id='b'), dict(visit_id='c', result={}, correct=True)])
        result = evaluation.paired_counts(left, right)
        self.assertEqual(result['paired_scored'], 1)
        self.assertEqual(result['excluded_from_paired'], 2)
        self.assertEqual(result['candidate_correct'], 1)
        self.assertEqual(result['fixed_errors'], 1)

    def test_different_visit_sets_rejected(self):
        with self.assertRaises(ValueError):
            evaluation.paired_counts(dict(visits=[dict(visit_id='a')]), dict(visits=[]))
