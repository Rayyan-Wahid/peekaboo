from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless((ROOT / 'reports/latest.json').exists(), 'Run the local experiment first')
class DashboardSmoke(unittest.TestCase):
    def test_results_and_both_replay_modes(self):
        from streamlit import file_util
        file_util.CONFIG_FOLDER_NAME = str(ROOT / '.cache/streamlit')
        self.assertEqual(Path(file_util.get_streamlit_file_path('machine_id_v4')).drive.upper(), 'D:')
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_file(str(ROOT / 'src/peekaboo/dashboard.py'), default_timeout=60).run()
        self.assertFalse(list(app.exception), list(app.exception))
        self.assertEqual(app.metric[0].label, 'Test accuracy')
        self.assertIn('Fresh visit', [tab.label for tab in app.tabs])
        self.assertIn('Reliability audit', [tab.label for tab in app.tabs])
        if (ROOT / 'reports/prospective-v1/comparison.json').exists():
            self.assertTrue(any('Original baseline: **19/19**' in item.value for item in app.markdown))
            self.assertTrue(any('excluded from paired scoring: 1' in item.value for item in app.markdown))
            pilot = next(item.value for item in app.dataframe if 'Original prediction' in item.value.columns)
            self.assertEqual(pilot.loc[pilot.Website == 'stackoverflow', 'Original prediction'].iloc[0], 'Not scored')
        if (ROOT / 'reports/model-data-audit/results.json').exists():
            self.assertIn('Model and data integrity checks', [item.value for item in app.subheader])
            self.assertTrue(any('Randomized-label seed' in item.value.columns for item in app.dataframe))
        if (ROOT / 'reports/development-v1/results.json').exists():
            self.assertTrue(any('Accuracy on scored development visits' in item.value for item in app.markdown))
            if (ROOT / 'reports/development-v4/results.json').exists():
                self.assertTrue(any('65/78 correct' in item.value for item in app.markdown))
                app.selectbox[1].select_index(3).run()
                self.assertFalse(list(app.exception), list(app.exception))
                self.assertTrue(any('100.0%' in item.value for item in app.markdown))
        if (ROOT / 'reports/fresh-demo/latest.json').exists():
            import json
            fresh = json.loads((ROOT / 'reports/fresh-demo/latest.json').read_text())
            if not fresh.get('quality_errors') and 'result' in fresh:
                self.assertTrue(any('Predicted: ' + fresh['result']['prediction'] in item.value
                                    for item in app.markdown))
        if (ROOT / 'reports/repeatability-v2/results.json').exists():
            self.assertIn('Targeted repeatability checks', [item.value for item in app.subheader])
            repeat_tables = [item.value for item in app.dataframe if 'Correct / scored' in item.value.columns]
            self.assertEqual(len(repeat_tables), 1)
            self.assertIn('6/6', repeat_tables[0]['Correct / scored'].tolist())
            self.assertTrue(any('65/78 correct' in item.value for item in app.markdown))
        app.button[0].click().run()
        self.assertFalse(list(app.exception), list(app.exception))
        self.assertTrue(any('Original classifier:' in item.value for item in app.markdown))
        app.select_slider[0].set_value(20)
        app.button[0].click().run()
        self.assertFalse(list(app.exception), list(app.exception))
        self.assertTrue(any('Retrained classifier:' in item.value for item in app.markdown))


if __name__ == '__main__':
    unittest.main()
