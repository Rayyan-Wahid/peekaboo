import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('loading_analysis',
    Path(__file__).resolve().parents[1] / 'scripts/analyze-loading.py')
analysis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analysis)


class NavigationTimingTests(unittest.TestCase):
    def test_unfinished_and_invalid_events_are_missing(self):
        for nav in ({}, {'end': 0}, {'end': 5, 'start': 10}, {'end': 'bad'}):
            self.assertIsNone(analysis.timing(nav, 'end', 'start'))

    def test_elapsed_time_preserves_zero_start(self):
        self.assertEqual(analysis.timing({'end': 125, 'start': 0}, 'end', 'start'), 125)
        self.assertEqual(analysis.timing({'end': 125, 'start': 100}, 'end', 'start'), 25)

    def test_missing_load_is_not_counted_as_fast(self):
        rows = [dict(ready_state='complete', load_event_ms=100),
                dict(ready_state='interactive', load_event_ms=None)]
        result = analysis.summarize(rows)
        self.assertEqual(result['load_event_ms'], {'observed': 1, 'median': 100})
        self.assertEqual(result['load_event_missing'], 1)
