"""Public dashboard built from the approved design and aggregate reports."""
import json
from pathlib import Path

import pandas as pd
import streamlit as st


assets = Path(__file__).resolve().parent / 'src/peekaboo'
st.set_page_config(page_title='Peekaboo | Traffic privacy research', page_icon='◉', layout='wide')

report = json.loads((assets / 'cloud-results.json').read_text(encoding='utf-8'))
baseline = report['baseline']['test']['per_class']
per_site = pd.DataFrame.from_dict(
    {site: baseline[site] for site in report['classes']}, orient='index'
).reset_index(names='Website')
settings = pd.read_csv(assets / 'defense-reserved.csv')
settings['Accuracy'] = settings['Accuracy'].map('{:.2%}'.format)
settings['Macro F1'] = settings['Macro F1'].map('{:.3f}'.format)
for field in ('Mean packet delay (ms)', 'P95 delay (ms)'):
    settings[field] = settings[field].map('{:.2f}'.format)

page = (assets / 'hosted-dashboard.html').read_text(encoding='utf-8')
page = page.replace('<!-- BASELINE_TABLE -->', per_site.to_html(index=False, float_format='%.3f'))
page = page.replace('<!-- DEFENSE_TABLE -->', settings.to_html(index=False))
# The fragment is committed project source. The report tables escape their cell contents.
st.html(page, unsafe_allow_javascript=True)
