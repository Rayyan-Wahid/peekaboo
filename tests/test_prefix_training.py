import importlib.util
from pathlib import Path
import unittest
import numpy as np

spec = importlib.util.spec_from_file_location('prefix_training',
    Path(__file__).resolve().parents[1] / 'scripts/compare-prefix-training.py')
analysis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analysis)


class PrefixTests(unittest.TestCase):
    def test_relative_cutoff_preserves_aligned_fields_and_input(self):
        trace = {'time': np.array([2., 4., 7., 8.]),
                 'size': np.array([10, 20, 30, 40]),
                 'direction': np.array([1, -1, 1, -1]), 'flow': np.array([0, 0, 1, 1])}
        result = analysis.prefix(trace, 5)
        for key in trace:
            np.testing.assert_array_equal(result[key], trace[key][:3])
        result['size'][0] = 999
        self.assertEqual(trace['size'][0], 10)

    def test_invalid_cutoff_rejected(self):
        with self.assertRaises(ValueError):
            analysis.prefix({'time': np.array([0.])}, 0)
