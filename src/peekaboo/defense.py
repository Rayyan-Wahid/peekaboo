"""Bounded, timing-only defenses simulated on extracted metadata traces.

Every strategy has the same interface and return structure::

    strategy(trace, max_delay_ms, seed, source_hash) -> (defended_trace, costs)

``trace`` holds equal-length 1-D arrays ``time`` (seconds, nondecreasing),
``size`` (positive TCP payload bytes), ``direction`` (+1 out / -1 in) and
``flow`` (anonymous connection index). The returned trace is a new dict with the
same keys, sorted by simulated delivery time. Packets and sizes are never added,
removed, or changed, and delivery may extend beyond the original 20 s window.
Inputs are never mutated. Scheduling sees only timestamps, directions, flows,
the experiment seed, and the capture hash: never site labels or predictions.

These are offline timestamp simulations. They cannot model TCP/browser
feedback, application dependencies, retransmissions, or real page-load time;
zero byte overhead is a consequence of the simulation, not a measurement.
See docs/defense/strategies.md for each scheduling rule and hypothesis.
"""
import hashlib
from numbers import Real

import numpy as np

TRACE_KEYS = ('time', 'size', 'direction', 'flow')
COST_KEYS = ('mean_packet_delay_ms', 'p95_packet_delay_ms', 'max_packet_delay_ms',
             'trace_finish_extension_ms', 'byte_overhead_percent')


def validate_trace(trace):
    """Return float timestamps after checking the documented trace contract."""
    missing = [key for key in TRACE_KEYS if key not in trace]
    if missing:
        raise ValueError(f'Trace is missing required arrays: {missing}')
    arrays = {key: np.asarray(values) for key, values in trace.items()}
    shapes = {key: array.shape for key, array in arrays.items()}
    if any(array.ndim != 1 for array in arrays.values()) or len(set(shapes.values())) != 1:
        raise ValueError(f'Trace arrays must be one-dimensional with equal lengths: {shapes}')
    times = arrays['time'].astype(float)
    if not len(times) or not np.isfinite(times).all() or (np.diff(times) < 0).any():
        raise ValueError('Trace input must be finite, nonempty, and time ordered')
    if (arrays['size'] <= 0).any():
        raise ValueError('Packet sizes must be positive payload byte counts')
    if not set(np.unique(arrays['direction']).tolist()).issubset({-1, 1}):
        raise ValueError('Packet directions must be +1 (outgoing) or -1 (incoming)')
    return times


def validate_bound(max_delay_ms, label='Jitter'):
    if isinstance(max_delay_ms, bool) or not isinstance(max_delay_ms, Real):
        raise ValueError(f'{label} bound must be a number of milliseconds')
    if not np.isfinite(max_delay_ms) or max_delay_ms < 0:
        raise ValueError(f'{label} bound must be finite and nonnegative')
    return float(max_delay_ms) / 1000


def _rng(seed, source_hash, tag=None):
    # The untagged form is the starter's derivation and must stay unchanged so
    # reference jitter results reproduce. Tags keep strategy streams separate.
    key = f'{seed}:{source_hash}' if tag is None else f'{tag}:{seed}:{source_hash}'
    seed_bytes = hashlib.sha256(key.encode()).digest()[:8]
    return np.random.default_rng(int.from_bytes(seed_bytes, 'big'))


def _finish(trace, times, delivered):
    """Sort by delivery (stable: ties keep original order) and compute costs."""
    order = np.argsort(delivered, kind='stable')
    result = {key: np.asarray(values)[order].copy() for key, values in trace.items()}
    result['time'] = delivered[order]
    delays_ms = (delivered - times) * 1000
    costs = {'mean_packet_delay_ms': float(delays_ms.mean()),
             'p95_packet_delay_ms': float(np.percentile(delays_ms, 95)),
             'max_packet_delay_ms': float(delays_ms.max()),
             'trace_finish_extension_ms': float((delivered.max() - times[-1]) * 1000),
             'byte_overhead_percent': 0.0}
    return result, costs


def jitter_trace(trace, max_delay_ms, seed, source_hash):
    """Starter: independent uniform delay per packet, then per-flow/direction FIFO.

    Each packet draws U[0, bound). Inside one (flow, direction) a packet is never
    delivered before its predecessor, so it may inherit the predecessor's later
    delivery time. That inherited wait is still within the bound because the
    predecessor arrived no later and waited at most the bound.
    """
    bound = validate_bound(max_delay_ms)
    times = validate_trace(trace)
    rng = _rng(seed, source_hash)
    delayed = times + rng.uniform(0, bound, len(times))
    # Do not reorder packets inside a TCP direction. Directions/flows may interleave.
    previous = {}
    for i, (flow, direction) in enumerate(zip(trace['flow'], trace['direction'])):
        key = (int(flow), int(direction))
        delayed[i] = max(delayed[i], previous.get(key, delayed[i]))
        previous[key] = delayed[i]
    return _finish(trace, times, delayed)


def slot_trace(trace, max_delay_ms, seed=None, source_hash=None):
    """Deterministic periodic release slots of width ``max_delay_ms``.

    The slot clock starts at the visit's first packet (trace time 0). A packet
    arriving exactly on a slot boundary leaves immediately; any other packet waits
    for the next boundary, so each wait is below one slot width. ``seed`` and
    ``source_hash`` are accepted only for the common interface and are unused.
    Release time is a nondecreasing function of arrival, so the global packet
    order (and therefore every flow/direction order and burst sequence) is kept.
    """
    slot = validate_bound(max_delay_ms, 'Slot')
    times = validate_trace(trace)
    if slot == 0:
        return _finish(trace, times, times.copy())
    base = np.floor(times / slot) * slot
    on_boundary = np.isclose(base, times, rtol=0, atol=1e-12)
    delivered = np.where(on_boundary, times, base + slot)
    # Floating-point guards: never early, never more than one slot late.
    delivered = np.minimum(np.maximum(delivered, times), times + slot)
    return _finish(trace, times, delivered)


def batch_trace(trace, max_delay_ms, seed, source_hash):
    """Stochastic per-direction burst batching with a bounded hold.

    For each direction separately (all flows together), the first unbatched packet
    opens a batch and draws a hold time H ~ U[0, bound). Every packet of that
    direction arriving no later than open + H joins the batch, and the whole batch
    is released together at open + H. The next packet of that direction opens a
    new batch. The opening packet waits H; later members wait less, so every wait
    is below the bound. Batch release times strictly increase within a direction;
    members keep their original order, so per-flow/direction order is preserved,
    while the interleaving between directions changes.
    """
    bound = validate_bound(max_delay_ms, 'Batch')
    times = validate_trace(trace)
    directions = np.asarray(trace['direction'])
    delivered = times.copy()
    rng = _rng(seed, source_hash, 'batch')
    for direction in (1, -1):
        index = np.flatnonzero(directions == direction)
        arrivals = times[index]
        start = 0
        while start < len(index):
            hold = rng.uniform(0, bound) if bound else 0.0
            deadline = arrivals[start] + hold
            stop = int(np.searchsorted(arrivals, deadline, side='right'))
            delivered[index[start:stop]] = deadline
            start = stop
    return _finish(trace, times, delivered)


# name -> function and whether repeated seeds produce different schedules.
STRATEGIES = {
    'jitter': {'function': jitter_trace, 'stochastic': True},
    'slots': {'function': slot_trace, 'stochastic': False},
    'batch': {'function': batch_trace, 'stochastic': True},
}
