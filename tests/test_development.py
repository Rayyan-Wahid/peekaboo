import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from peekaboo.development import evaluate, check_visit, summarize_batches
from peekaboo.features import file_hash


class DevelopmentEvaluation(unittest.TestCase):
    def test_summary_pools_counts_and_rejects_duplicate_or_mixed_models(self):
        first = dict(model_sha256='same', attempted=2, scored=1, unscored=1, correct=1,
                     visits=[{'visit_id': 'a'}, {'visit_id': 'b'}])
        second = dict(model_sha256='same', attempted=3, scored=3, unscored=0, correct=1,
                      visits=[{'visit_id': str(i)} for i in range(3)])
        self.assertEqual(summarize_batches([first, second])['accuracy_on_scored'], .5)
        with self.assertRaises(ValueError):
            summarize_batches([first, first])
        with self.assertRaises(ValueError):
            summarize_batches([first, dict(second, model_sha256='different')])

    def test_failures_remain_counted_and_model_is_not_changed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'purpose.json').write_text(json.dumps({'role': 'development'}))
            session = root / 'session'
            session.mkdir()
            model = root / 'model.joblib'
            model.write_bytes(b'fixture; estimator is mocked')
            capture = session / 'one.pcapng'
            capture.write_bytes(b'capture fixture')
            capture.with_suffix('.png').write_bytes(b'screenshot fixture')
            capture.with_suffix('.capture.log').write_text('Packets received/dropped on interface test: 10/0')
            row = {'visit_id': 'one', 'session_id': 'session', 'site_id': 'github',
                   'status': 'candidate', 'capture': capture.name,
                   'sha256': file_hash(capture), 'proxy_port': 1234}
            failed = dict(row, visit_id='two', status='failed')
            (session / 'manifest.jsonl').write_text('\n'.join(map(json.dumps, [row, failed])))
            with patch('peekaboo.development.predict_capture', return_value={'prediction': 'github'}) as predict:
                result = evaluate(root, model, root / 'report.json')
            self.assertEqual((result['attempted'], result['scored'], result['unscored']), (2, 1, 1))
            self.assertEqual(result['correct'], 1)
            predict.assert_called_once()
            with patch('peekaboo.development.predict_capture', side_effect=RuntimeError('Extraction failed')):
                failed_result = evaluate(root, model, root / 'failed-report.json')
            self.assertEqual(failed_result['scored'], 0)
            self.assertIsNone(failed_result['accuracy_on_scored'])
            self.assertEqual(failed_result['unscored'], 2)
            with self.assertRaises(FileExistsError):
                evaluate(root, model, root / 'report.json')

    def test_reserved_data_cannot_be_scored(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'purpose.json').write_text(json.dumps({'role': 'final'}))
            with self.assertRaisesRegex(ValueError, 'development'):
                evaluate(root, root / 'model', root / 'output')

    def test_capture_outside_session_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                check_visit(Path(directory), {'capture': '../outside.pcapng'})

    def test_missing_evidence_is_not_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            _, errors = check_visit(Path(directory), {'capture': 'missing.pcapng', 'status': 'candidate'})
            self.assertEqual(len(errors), 3)


if __name__ == '__main__':
    unittest.main()
