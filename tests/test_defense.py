"""Partner-owned defense tests, separated from shared feature tests at handoff."""
import copy
import hashlib
import inspect
import unittest
from unittest.mock import patch

import numpy as np

from peekaboo import defense
from peekaboo.defense import COST_KEYS, STRATEGIES, batch_trace, jitter_trace, slot_trace
from peekaboo.features import feature_vector


def trace():
    return {'time': np.array([0., .001, .002, .004, .008]),
            'size': np.array([100, 200, 500, 50, 600]),
            'direction': np.array([1, 1, -1, 1, -1]),
            'flow': np.array([0, 0, 0, 1, 0])}


def random_trace(seed, count=300, flows=4):
    rng = np.random.default_rng(seed)
    gaps = rng.exponential(0.004, count)
    gaps[rng.random(count) < 0.15] = 0          # tied timestamps
    return {'time': np.cumsum(gaps) - gaps[0],
            'size': rng.integers(1, 1500, count),
            'direction': rng.choice([-1, 1], count).astype(np.int8),
            'flow': rng.integers(0, flows, count).astype(np.int32)}


def groups(t, keys=('flow', 'direction')):
    """Map each (flow, direction) to its packet indices in time order."""
    result = {}
    for i in range(len(t['time'])):
        result.setdefault(tuple(int(t[k][i]) for k in keys), []).append(i)
    return result


class StubRng:
    """Returns hand-chosen hold times so batch schedules can be computed by hand."""
    def __init__(self, values, bound):
        self.values, self.bound = list(values), bound

    def uniform(self, low, high):
        assert (low, high) == (0, self.bound)
        return self.values.pop(0)


class JitterChecks(unittest.TestCase):
    def test_zero_jitter_is_exact_control(self):
        original = trace()
        defended, costs = jitter_trace(original, 0, 42, 'source')
        for key in original:
            np.testing.assert_array_equal(original[key], defended[key])
        self.assertTrue(all(value == 0 for value in costs.values()))

    def test_seeded_delays_bounded_and_preserve_bytes_and_direction_order(self):
        original = trace()
        defended, costs = jitter_trace(original, 100, 42, 'source')
        again, _ = jitter_trace(original, 100, 42, 'source')
        np.testing.assert_array_equal(defended['time'], again['time'])
        self.assertLessEqual(costs['max_packet_delay_ms'], 100 + 1e-9)
        self.assertGreaterEqual(costs['mean_packet_delay_ms'], 0)
        self.assertEqual(defended['size'].sum(), original['size'].sum())
        for flow in (0, 1):
            for direction in (-1, 1):
                a = (original['flow'] == flow) & (original['direction'] == direction)
                b = (defended['flow'] == flow) & (defended['direction'] == direction)
                np.testing.assert_array_equal(original['size'][a], defended['size'][b])
                self.assertTrue((defended['time'][b] >= original['time'][a]).all())
        np.testing.assert_array_equal(original['time'], trace()['time'])

    def test_starter_seed_derivation_is_unchanged(self):
        # Regression for reference reproduction: same RNG stream as the starter.
        original = trace()
        digest = hashlib.sha256(b'42:source').digest()[:8]
        draws = np.random.default_rng(int.from_bytes(digest, 'big')).uniform(0, 0.1, 5)
        expected = original['time'] + draws
        for i in range(1, 5):   # starter FIFO rule within (flow, direction)
            same = [j for j in range(i) if original['flow'][j] == original['flow'][i]
                    and original['direction'][j] == original['direction'][i]]
            if same:
                expected[i] = max(expected[i], expected[same[-1]])
        defended, _ = jitter_trace(original, 100, 42, 'source')
        np.testing.assert_allclose(defended['time'], np.sort(expected), rtol=0, atol=0)

    def test_adversarial_close_packets_never_reorder_within_flow_direction(self):
        # Independent draws would swap these 0.1 ms-apart packets about half the time.
        original = {'time': np.array([0., .0001, .0002]), 'size': np.array([100, 200, 300]),
                    'direction': np.array([1, 1, -1]), 'flow': np.array([0, 0, 0])}
        swapped_across_directions = 0
        for seed in range(200):
            defended, _ = jitter_trace(original, 100, seed, 'adversarial')
            out = defended['direction'] == 1
            np.testing.assert_array_equal(defended['size'][out], [100, 200])
            swapped_across_directions += defended['direction'][0] == -1
        self.assertGreater(swapped_across_directions, 0, 'directions may still interleave differently')


class SlotChecks(unittest.TestCase):
    def test_hand_computed_slots(self):
        original = {'time': np.array([0., .003, .010, .012, .025]),
                    'size': np.array([10, 20, 30, 40, 50]),
                    'direction': np.array([1, -1, -1, 1, 1]), 'flow': np.array([0, 0, 1, 0, 1])}
        defended, costs = slot_trace(original, 10, 42, 'x')
        np.testing.assert_allclose(defended['time'], [0., .010, .010, .020, .030], atol=1e-12)
        np.testing.assert_array_equal(defended['size'], original['size'])   # global order kept
        self.assertAlmostEqual(costs['mean_packet_delay_ms'], 4.0)          # (0+7+0+8+5)/5
        self.assertAlmostEqual(costs['max_packet_delay_ms'], 8.0)
        self.assertAlmostEqual(costs['trace_finish_extension_ms'], 5.0)

    def test_tied_timestamps_and_boundary_packets(self):
        original = {'time': np.array([.005, .005, .005, .020]), 'size': np.array([1, 2, 3, 4]),
                    'direction': np.array([1, -1, 1, -1]), 'flow': np.array([0, 0, 1, 1])}
        defended, _ = slot_trace(original, 10, None, None)
        np.testing.assert_allclose(defended['time'], [.010, .010, .010, .020], atol=1e-12)
        np.testing.assert_array_equal(defended['size'], [1, 2, 3, 4])

    def test_deterministic_regardless_of_seed_or_hash(self):
        original = random_trace(1)
        first, _ = slot_trace(original, 20, 42, 'a')
        second, _ = slot_trace(original, 20, 7, 'b')
        np.testing.assert_array_equal(first['time'], second['time'])

    def test_burst_sequence_unchanged(self):
        original = random_trace(2)
        defended, _ = slot_trace(original, 50, None, None)
        np.testing.assert_array_equal(defended['direction'], original['direction'])
        before, after = feature_vector(original), feature_vector(defended)
        for name in ('out_bursts', 'in_bursts', 'out_burst_bytes_mean', 'in_burst_packets_max'):
            self.assertEqual(before[name], after[name])


class BatchChecks(unittest.TestCase):
    def test_hand_computed_batches(self):
        original = {'time': np.array([0., .002, .004, .006, .030]),
                    'size': np.array([10, 20, 30, 40, 50]),
                    'direction': np.array([1, 1, -1, 1, -1]), 'flow': np.array([0, 1, 0, 0, 0])}
        # Outgoing holds 5 ms then 1 ms; incoming holds 8 ms then 9 ms.
        with patch.object(defense, '_rng', return_value=StubRng([.005, .001, .008, .009], .01)):
            defended, costs = batch_trace(original, 10, 42, 'x')
        np.testing.assert_allclose(defended['time'], [.005, .005, .007, .012, .039], atol=1e-12)
        np.testing.assert_array_equal(defended['size'], [10, 20, 40, 30, 50])
        np.testing.assert_array_equal(defended['direction'], [1, 1, 1, -1, -1])   # 4 bursts -> 2
        self.assertAlmostEqual(costs['mean_packet_delay_ms'], 5.2)                 # (5+3+8+1+9)/5
        self.assertAlmostEqual(costs['max_packet_delay_ms'], 9.0)
        self.assertAlmostEqual(costs['trace_finish_extension_ms'], 9.0)

    def test_order_preserved_within_each_direction_across_flows(self):
        original = random_trace(3)
        defended, _ = batch_trace(original, 50, 42, 'h')
        for direction in (-1, 1):
            np.testing.assert_array_equal(defended['size'][defended['direction'] == direction],
                                          original['size'][original['direction'] == direction])

    def test_batching_merges_same_direction_runs(self):
        original = random_trace(4)
        defended, _ = batch_trace(original, 100, 42, 'h')
        self.assertLess(feature_vector(defended)['out_bursts'], feature_vector(original)['out_bursts'])


class CommonContract(unittest.TestCase):
    """Properties every strategy must satisfy."""

    def test_signature_has_no_label_or_outcome_inputs(self):
        for name, entry in STRATEGIES.items():
            params = list(inspect.signature(entry['function']).parameters)
            self.assertEqual(params, ['trace', 'max_delay_ms', 'seed', 'source_hash'], name)

    def test_extra_trace_keys_do_not_influence_schedule(self):
        for name, entry in STRATEGIES.items():
            plain = random_trace(5)
            labelled = {**random_trace(5), 'label_like': np.arange(len(plain['time']))[::-1]}
            a, _ = entry['function'](plain, 20, 42, 'h')
            b, _ = entry['function'](labelled, 20, 42, 'h')
            np.testing.assert_array_equal(a['time'], b['time'], err_msg=name)

    def test_zero_delay_identity(self):
        for name, entry in STRATEGIES.items():
            original = random_trace(6)
            defended, costs = entry['function'](original, 0, 42, 'h')
            for key in original:
                np.testing.assert_array_equal(defended[key], original[key], err_msg=name)
            self.assertEqual(set(costs), set(COST_KEYS))
            self.assertTrue(all(value == 0 for value in costs.values()), name)

    def test_properties_on_random_traces(self):
        for name, entry in STRATEGIES.items():
            for case in range(4):
                for bound in (5, 50):
                    original = random_trace(10 + case)
                    for array in original.values():
                        array.setflags(write=False)        # any in-place edit raises
                    snapshot = copy.deepcopy(original)
                    defended, costs = entry['function'](original, bound, 42, f'h{case}')
                    again, _ = entry['function'](original, bound, 42, f'h{case}')
                    label = f'{name} case={case} bound={bound}'
                    for key in original:
                        np.testing.assert_array_equal(original[key], snapshot[key], err_msg=label)
                        np.testing.assert_array_equal(defended[key], again[key], err_msg=label)
                        self.assertEqual(len(defended[key]), len(original[key]), label)
                    self.assertTrue(np.isfinite(defended['time']).all(), label)
                    self.assertTrue((np.diff(defended['time']) >= 0).all(), label)
                    self.assertEqual(costs['byte_overhead_percent'], 0.0)
                    self.assertLessEqual(costs['max_packet_delay_ms'], bound + 1e-9, label)
                    before, after = groups(original), groups(defended)
                    self.assertEqual(before.keys(), after.keys(), label)
                    for key, a in before.items():
                        b = after[key]
                        np.testing.assert_array_equal(original['size'][a], defended['size'][b], err_msg=label)
                        delays = defended['time'][b] - original['time'][a]
                        self.assertTrue((delays >= -1e-12).all() and (delays <= bound / 1000 + 1e-9).all(), label)

    def test_stochastic_strategies_depend_on_seed_and_capture_hash(self):
        original = random_trace(7)
        for name, entry in STRATEGIES.items():
            base, _ = entry['function'](original, 50, 42, 'h')
            other_seed, _ = entry['function'](original, 50, 43, 'h')
            other_hash, _ = entry['function'](original, 50, 42, 'g')
            if entry['stochastic']:
                self.assertFalse(np.array_equal(base['time'], other_seed['time']), name)
                self.assertFalse(np.array_equal(base['time'], other_hash['time']), name)
            else:
                np.testing.assert_array_equal(base['time'], other_seed['time'])

    def test_singleton_trace(self):
        for name, entry in STRATEGIES.items():
            single = {'time': np.array([0.]), 'size': np.array([99]), 'direction': np.array([1]),
                      'flow': np.array([3])}
            defended, costs = entry['function'](single, 20, 42, 'h')
            self.assertEqual(len(defended['time']), 1, name)
            self.assertLessEqual(costs['max_packet_delay_ms'], 20 + 1e-9, name)

    def test_packets_near_observation_boundary_are_retained(self):
        original = {'time': np.array([0., 19.95, 19.999]), 'size': np.array([5, 6, 7]),
                    'direction': np.array([1, -1, 1]), 'flow': np.array([0, 0, 0])}
        for name, entry in STRATEGIES.items():
            defended, costs = entry['function'](original, 100, 42, 'h')
            self.assertEqual(sorted(defended['size']), [5, 6, 7], name)
            self.assertGreaterEqual(defended['time'].max(), 19.999, name)
        defended, costs = slot_trace(original, 100, None, None)
        self.assertAlmostEqual(defended['time'][-1], 20.0)        # beyond the 20 s window
        self.assertAlmostEqual(costs['trace_finish_extension_ms'], 1.0)

    def test_invalid_bounds_fail_clearly(self):
        for name, entry in STRATEGIES.items():
            for bound in (-1, float('nan'), float('inf'), True, '20', None):
                with self.assertRaisesRegex(ValueError, 'bound', msg=f'{name} {bound!r}'):
                    entry['function'](trace(), bound, 42, 'h')

    def test_inconsistent_or_invalid_traces_fail_clearly(self):
        bad = {
            'empty': {k: np.array([]) for k in ('time', 'size', 'direction', 'flow')},
            'length mismatch': {**trace(), 'size': np.array([1, 2])},
            'missing flow': {k: v for k, v in trace().items() if k != 'flow'},
            'two-dimensional': {**trace(), 'time': np.zeros((5, 1))},
            'unordered': {**trace(), 'time': np.array([0., .002, .001, .004, .008])},
            'nonfinite': {**trace(), 'time': np.array([0., np.nan, .002, .004, .008])},
            'zero size': {**trace(), 'size': np.array([100, 0, 500, 50, 600])},
            'bad direction': {**trace(), 'direction': np.array([1, 0, -1, 1, -1])},
        }
        for name, entry in STRATEGIES.items():
            for case, value in bad.items():
                with self.assertRaises(ValueError, msg=f'{name}: {case}'):
                    entry['function'](value, 20, 42, 'h')


if __name__ == '__main__':
    unittest.main()
