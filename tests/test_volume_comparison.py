import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('volume_comparison',
    Path(__file__).resolve().parents[1] / 'scripts/compare-volume.py')
analysis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analysis)


class FeatureFamilyTests(unittest.TestCase):
    def test_families_remove_totals_and_keep_distribution_features(self):
        names = ['all_packets', 'out_bytes', 'in_bursts', 'out_size_median',
                 'duration', 'out_burst_packets_max', 'out_packet_fraction']
        families = analysis.families(names)
        self.assertEqual(families['without_absolute_totals'], [3, 4, 5, 6])
        self.assertEqual(families['size_distributions_and_direction_fractions'], [3, 6])
