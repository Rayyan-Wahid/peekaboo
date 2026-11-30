import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('session_diversity',
    Path(__file__).resolve().parents[1] / 'scripts/compare-session-diversity.py')
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class SessionSeparationTests(unittest.TestCase):
    def test_different_visits_in_same_session_are_rejected(self):
        with self.assertRaises(ValueError):
            audit.assert_disjoint(dict(visit_ids=['a'], session_ids=['s']),
                                  dict(visit_ids=['b'], session_ids=['s']))

    def test_same_visit_is_rejected_even_with_different_session(self):
        with self.assertRaises(ValueError):
            audit.assert_disjoint(dict(visit_ids=['a'], session_ids=['s']),
                                  dict(visit_ids=['a'], session_ids=['t']))

    def test_disjoint_sources_pass(self):
        audit.assert_disjoint(dict(visit_ids=['a'], session_ids=['s']),
                              dict(visit_ids=['b'], session_ids=['t']))
