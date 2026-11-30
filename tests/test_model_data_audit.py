import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch
import numpy as np

spec = importlib.util.spec_from_file_location('model_data_audit',
    Path(__file__).resolve().parents[1] / 'scripts/audit-model-data.py')
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class IndependentPacketTests(unittest.TestCase):
    def test_split_headers_boundary_overlap_and_window(self):
        request = b'CONNECT example.org:443 HTTP/1.1\r\n\r\n'
        response = b'HTTP/1.1 200 Connection established\r\n\r\n'
        def packet(t, source, seq, data):
            return f'{t}\t0\t{source}\t{seq}\t{len(data)}\t{data.hex()}'
        lines = [packet(1, 5000, 1, request[:10]),
                 packet(2, 5000, 11, request[10:] + b'abc'),
                 packet(3, 9000, 1, response + b'defgh'),
                 packet(22, 5000, len(request) + 4, b'excluded')]
        with patch.object(audit, 'executable', return_value='tshark'), patch.object(
                audit.subprocess, 'check_output', return_value='\n'.join(lines)):
            result = audit.independent_packets('example.pcapng', 9000)
        np.testing.assert_array_equal(result, [[0, 3, 1, 0], [1, 5, -1, 0]])
