"""Local, read-only results dashboard and clearly labeled saved-trace replay."""
import json
import os
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st


ROOT = Path(__file__).resolve().parents[2]
st.set_page_config(page_title='Peekaboo | Traffic privacy lab', page_icon='◉', layout='wide')
st.html(Path(__file__).with_name('dashboard-theme.html').read_text(encoding='utf-8'))

hosted = os.environ.get('PEEKABOO_HOSTED') == '1'
if hosted:
    report = json.loads(Path(__file__).with_name('cloud-results.json').read_text(encoding='utf-8'))
    run_name = 'experiment-v1'
else:
    latest = ROOT / 'reports/latest.json'
    if not latest.exists():
        st.info('The experiment has not finished yet. Run feature extraction and the experiment to populate this dashboard.')
        st.code('python -m peekaboo extract\npython -m peekaboo experiment')
        st.stop()
    run_name = json.loads(latest.read_text())['run_name']
    report = json.loads((ROOT / 'reports' / run_name / 'results.json').read_text())
    if report['status'] != 'complete':
        st.info('Experiment in progress. Results will appear after all comparisons complete.')
        st.stop()


st.caption(f"{len(report['classes'])} known websites · "
           f"{sum(report['split_counts'].values())} accepted traces · {run_name}")
if hosted:
    overview, defense, method = st.tabs(['Baseline results', 'Defense comparison', 'How it works'])
else:
    overview, defense, replay, fresh_tab, reliability, method = st.tabs(
        ['Baseline results', 'Defense comparison', 'Replay a trace', 'Fresh visit', 'Reliability audit', 'How it works'])

with overview:
    st.subheader('Historical baseline')
    st.caption('A held-out date split, not an estimate of accuracy on every future visit.')
    baseline = report['baseline']['test']
    a, b, c, d = st.columns(4)
    a.metric('Test accuracy', f"{baseline['accuracy']:.1%}")
    b.metric('Macro F1', f"{baseline['macro_f1']:.3f}")
    c.metric('Held-out test traces', baseline['samples'], help='Captures reserved from the original training and validation splits.')
    d.metric('Uniform guess expectation', f"{report['uniform_guess_expected_accuracy']:.0%}")
    st.write('The Random Forest was trained on October 28–29 and tuned on October 30. '
             'The October 31 captures were held out for final evaluation.')
    st.subheader('Which websites get confused?')
    classes = report['classes']
    confusion = pd.DataFrame(report['baseline']['test']['confusion_matrix'], index=classes, columns=classes)
    heat = confusion.rename_axis('Actual').reset_index().melt(id_vars='Actual', var_name='Predicted', value_name='Visits')
    chart = alt.Chart(heat).mark_rect().encode(
        x=alt.X('Predicted:N', sort=classes, axis=alt.Axis(labelAngle=-45)),
        y=alt.Y('Actual:N', sort=classes), color=alt.Color('Visits:Q', scale=alt.Scale(range=['#edf5fa', '#376eb9'])),
        tooltip=['Actual', 'Predicted', 'Visits']).properties(height=480)
    st.altair_chart(chart, width='stretch')
    with st.expander('Per-website results and split counts'):
        per_class = pd.DataFrame({site: baseline['per_class'][site] for site in classes}).T
        st.dataframe(per_class, width='stretch')
        st.dataframe(pd.DataFrame(report['class_counts']), width='stretch')

with defense:
    st.subheader('Can delays make recognition harder?')
    st.subheader('Final reserved evaluation')
    st.caption('Three sessions · 60 attempts · 59 scored · EFF in Session 3 was unscored after the page-loading check.')
    st.write('The undefended classifier was correct on 46 of 59 visits. At the preselected 20 ms jitter setting, '
             'accuracy rose from 77.97% to 80.23% for the original classifier and to 78.53% for the retrained classifier. '
             'With 100 ms batching, accuracy fell to 55.37% for the original classifier and recovered to 75.71% after retraining.')
    final = pd.read_csv(Path(__file__).with_name('defense-reserved.csv'))
    tradeoff = alt.Chart(final).mark_point(filled=True, size=70).encode(
        x=alt.X('Mean packet delay (ms):Q'),
        y=alt.Y('Accuracy:Q', scale=alt.Scale(domain=[0, 1]), axis=alt.Axis(format='%')),
        color=alt.Color('Strategy:N'), shape=alt.Shape('Classifier:N'),
        tooltip=['Strategy', 'Bound (ms)', 'Classifier', 'Seeds',
                 alt.Tooltip('Accuracy:Q', format='.2%'),
                 alt.Tooltip('Mean packet delay (ms):Q', format='.2f')])
    reference = alt.Chart(final[final['Strategy'].eq('No defense')].head(1)).mark_rule(
        strokeDash=[5, 4], color='#665e6e').encode(y='Accuracy:Q')
    st.altair_chart(reference + tradeoff, width='stretch')
    st.caption('Dashed line: undefended accuracy. Stochastic settings use the mean across three seeds on the same visits. '
               'Delay is simulated packet waiting time.')
    with st.expander('Compare all reserved settings'):
        st.dataframe(final.style.format({'Accuracy': '{:.2%}', 'Macro F1': '{:.3f}',
                                         'Mean packet delay (ms)': '{:.2f}', 'P95 delay (ms)': '{:.2f}'}),
                     hide_index=True, width='stretch')
    st.subheader('Partner defense validation')
    st.write('On 187 validation visits, batching with a 100 ms delay bound lowered original-model '
             'accuracy from 91.98% to 70.23%. Retraining on defended traffic brought accuracy to 91.44%. '
             'Mean simulated packet delay was 38.47 ms.')
    with st.expander('Compare all validation settings'):
        st.caption('Accuracy and delay are averaged across seeds 42, 43 and 44 for jitter and batching. '
                   'Release slots use one deterministic schedule. Delay measures simulated packet waiting time.')
        st.markdown(Path(__file__).with_name('defense-validation.md').read_text(encoding='utf-8'))
    st.caption('[Partner validation report](https://github.com/Rayyan-Wahid/peekaboo/blob/c2c8d2d/docs/defense/results.md)')
    st.subheader('Starter jitter on the historical test split')
    st.write('Lower classification accuracy means more privacy in this experiment. '
             'The adaptive classifier is retrained on the same kind of jitter it later sees.')
    records = []
    for item in report['defense']:
        for key, label in [('fixed', 'Original classifier'), ('adaptive', 'Retrained classifier')]:
            records.append({'Jitter bound (ms)': item['max_delay_ms'], 'Classifier': label,
                'Accuracy': item[key]['test']['accuracy'], 'Macro F1': item[key]['test']['macro_f1'],
                'Seed': item['seed'],
                'Mean simulated packet delay (ms)': item['test_simulated_costs']['mean_packet_delay_ms'],
                'Mean simulated trace extension (ms)': item['test_simulated_costs']['trace_finish_extension_ms']})
    frame = pd.DataFrame(records)
    summary = frame.groupby(['Jitter bound (ms)', 'Classifier'], as_index=False).mean(numeric_only=True).drop(columns='Seed')
    line = alt.Chart(summary).mark_line(point=True).encode(
        x=alt.X('Jitter bound (ms):Q'),
        y=alt.Y('Accuracy:Q', scale=alt.Scale(domain=[0, 1]), axis=alt.Axis(format='%')),
        color='Classifier:N', tooltip=['Jitter bound (ms)', 'Classifier', alt.Tooltip('Accuracy:Q', format='.1%')])
    st.altair_chart(line, width='stretch')
    st.dataframe(summary, hide_index=True, width='stretch')
    st.info('Timestamp simulation only. Captured byte overhead is 0% by construction. '
            'These delay values are not measured page-load times. Nonzero bounds use three simulation seeds.')

if not hosted:
    import joblib
    import numpy as np
    from peekaboo.defense import jitter_trace
    from peekaboo.features import feature_vector, load_trace
    from peekaboo.development import summarize_batches

    with replay:
        st.subheader('Replay a held-out capture')
        st.write('This uses an existing October 31 capture. It does not open a website or make a fresh network measurement.')
        rows = [json.loads(line) for line in (ROOT / 'data/processed/analysis-v1/visits.jsonl').read_text().splitlines()]
        test_rows = [row for row in rows if row['split'] == 'test']
        selected = st.selectbox('Saved test trace', range(len(test_rows)),
            format_func=lambda i: f"{test_rows[i]['site_id']} · {test_rows[i]['visit_id'][:8]}")
        bound = st.select_slider('Simulated jitter bound (ms)', options=report['config']['defense']['max_delay_ms'], value=0)
        if st.button('Predict this saved trace', type='primary'):
            row = test_rows[selected]
            trace = load_trace(ROOT / 'data/processed/analysis-v1/traces' / (row['visit_id'] + '.npz'))
            trace, costs = jitter_trace(trace, bound, report['config']['defense']['seeds'][0], row['sha256'])
            vector = feature_vector(trace)
            fixed = joblib.load(ROOT / 'models' / run_name / 'baseline.joblib')
            models = [('Original classifier', fixed)]
            if bound:
                models.append(('Retrained classifier', joblib.load(ROOT / 'models' / run_name / f'adaptive-{bound}ms.joblib')))
            for label, bundle in models:
                values = np.asarray([[vector[name] for name in bundle['features']]])
                probabilities = bundle['model'].predict_proba(values)[0]
                scores = pd.DataFrame({'Website': bundle['classes'], 'Forest score': probabilities}).sort_values('Forest score', ascending=False)
                predicted = scores.iloc[0]['Website']
                st.write(f"**{label}: {predicted}** · actual website: {row['site_id']}")
                st.dataframe(scores.head(3), hide_index=True, width='stretch')
            st.caption('Forest scores are not calibrated confidence. The model always chooses among the 20 known sites.')

    with fresh_tab:
        st.subheader('Latest fresh controlled visit')
        st.write('This is a separately collected visit, not a replay of the historical test set.')
        fresh_path = ROOT / 'reports/fresh-demo/latest.json'
        if not fresh_path.exists():
            st.info('No fresh visit has been recorded yet.')
        else:
            try:
                fresh = json.loads(fresh_path.read_text())
                st.caption(f"Recorded UTC: {fresh['recorded_utc']} · visit {fresh['visit_id']}")
                errors = fresh.get('quality_errors', [])
                if errors:
                    st.error('Capture quality checks failed: ' + '; '.join(errors))
                elif 'result' not in fresh:
                    st.warning('This visit has no prediction result.')
                else:
                    actual, predicted = fresh['site_id'], fresh['result']['prediction']
                    st.write(f'**Predicted: {predicted}** · visited website: {actual}')
                    if actual == predicted:
                        st.success('The prediction matched this visit.')
                    else:
                        st.warning('The prediction did not match this visit.')
                    st.dataframe(pd.DataFrame(fresh['result']['top_three']), hide_index=True, width='stretch')
                    st.caption('One visit is not an accuracy estimate. Forest scores are not calibrated confidence.')
                if fresh.get('visual_review') == 'pending':
                    st.info('The saved record still marks screenshot review as pending.')
            except (OSError, ValueError, KeyError, TypeError) as error:
                st.error(f'The saved fresh-visit report could not be displayed: {error}')
        st.write('Collect a new visit from PowerShell using a separate browser profile:')
        st.code('.\\scripts\\fresh-demo.ps1 -Site github', language='powershell')
        st.subheader('Development sessions')
        development_paths = sorted((ROOT / 'reports').glob('development-v*/results.json'))
        if development_paths:
            try:
                batches = [json.loads(path.read_text()) for path in development_paths]
                totals = summarize_batches(batches)
                st.write(f"All development batches: {totals['correct']}/{totals['scored']} correct; "
                         f"{totals['unscored']} unscored of {totals['attempted']} attempts.")
                st.dataframe(pd.DataFrame([{'Batch': path.parent.name, 'Attempts': item['attempted'],
                    'Scored': item['scored'], 'Correct': item['correct'], 'Unscored': item['unscored'],
                    'Accuracy': item['accuracy_on_scored']} for path, item in zip(development_paths, batches)]),
                    hide_index=True, width='stretch')
                chosen = st.selectbox('Development batch details', range(len(batches)),
                                      format_func=lambda i: development_paths[i].parent.name)
                development_path, development = development_paths[chosen], batches[chosen]
                st.write(f"Attempts: {development['attempted']} · scored: {development['scored']} · "
                         f"unscored: {development['unscored']}")
                accuracy = development['accuracy_on_scored']
                if accuracy is not None:
                    st.write(f"Accuracy on scored development visits: **{accuracy:.1%}**")
                records = [{'Website': visit['site_id'],
                            'Prediction': visit.get('result', {}).get('prediction', 'Not scored'),
                            'Quality issues': '; '.join(visit.get('quality_errors', []))}
                           for visit in development['visits']]
                st.dataframe(pd.DataFrame(records), hide_index=True, width='stretch')
                st.caption('Development data only; not the reserved final test. Screenshot review remains separate.')
                review_path = development_path.with_name('visual-review.json')
                if review_path.exists():
                    with st.expander('Recorded screenshot observations'):
                        st.dataframe(pd.DataFrame(json.loads(review_path.read_text()))[
                            ['site_id', 'observation']], hide_index=True, width='stretch')
            except (OSError, ValueError, KeyError, TypeError) as error:
                st.error(f'The development report could not be displayed: {error}')
        else:
            st.info('No completed development-batch evaluation yet.')

        repeat_paths = sorted((ROOT / 'reports').glob('repeatability-v*/results.json'))
        if repeat_paths:
            st.subheader('Targeted repeatability checks')
            st.caption('Selected websites only; excluded from the 20-site development totals. '
                       'Differences between runs do not establish their cause.')
            try:
                repeats = [json.loads(path.read_text()) for path in repeat_paths]
                summarize_batches(repeats)  # Check model identity and duplicate visits, without pooling results.
                st.dataframe(pd.DataFrame([{
                    'Batch': path.parent.name,
                    'Sites': ', '.join(item['purpose']['planned_sites']),
                    'Launch context': item['purpose'].get('launch_context', 'Not recorded'),
                    'Correct / scored': f"{item['correct']}/{item['scored']}",
                    'Unscored': item['unscored'], 'Accuracy': item['accuracy_on_scored']
                } for path, item in zip(repeat_paths, repeats)]), hide_index=True, width='stretch')
            except (OSError, ValueError, KeyError, TypeError) as error:
                st.error(f'The repeatability reports could not be displayed: {error}')

    with reliability:
        st.subheader('Prospective baseline comparison')
        pilot_folder = ROOT / 'reports/prospective-v1'
        pilot_path = pilot_folder / 'comparison.json'
        if not pilot_path.exists():
            st.info('No prospective comparison report is available locally.')
        else:
            try:
                pilot = json.loads(pilot_path.read_text())
                scored = pilot['paired_scored']
                st.write(f"Original baseline: **{pilot['baseline_correct']}/{scored}** · "
                         f"Session candidate: **{pilot['candidate_correct']}/{scored}**")
                st.write(f"Attempts: {pilot['attempted']} · excluded from paired scoring: "
                         f"{pilot['excluded_from_paired']} · fixes: {pilot['fixed_errors']} · "
                         f"new errors: {pilot['new_errors']}")
                original = json.loads((pilot_folder / 'baseline.json').read_text())
                candidate = json.loads((pilot_folder / 'candidate.json').read_text())
                candidate_visits = {row['visit_id']: row for row in candidate['visits']}
                st.dataframe(pd.DataFrame([{
                    'Website': row['site_id'],
                    'Original prediction': row.get('result', {}).get('prediction', 'Not scored'),
                    'Candidate prediction': candidate_visits[row['visit_id']].get('result', {}).get('prediction', 'Not scored'),
                    'Original quality issues': '; '.join(row.get('quality_errors', [])),
                    'Candidate quality issues': '; '.join(candidate_visits[row['visit_id']].get('quality_errors', []))
                } for row in original['visits']]), hide_index=True, width='stretch')
                if pilot['fixed_errors'] == pilot['new_errors'] == 0:
                    st.info('No observed candidate advantage in this pilot. The original baseline remains the shared model.')
                st.caption('One prospective session, not the final joint defense evaluation. '
                           'Earlier session variability remains unresolved; no automatic model promotion.')
                review_path = pilot_folder / 'visual-review.json'
                if review_path.exists():
                    observations = json.loads(review_path.read_text())
                    with st.expander(f'Recorded pilot screenshot observations ({len(observations)})'):
                        st.dataframe(pd.DataFrame(observations)[['site_id', 'observation']],
                                     hide_index=True, width='stretch')
                else:
                    st.warning('Pilot screenshot review is pending.')
            except (OSError, ValueError, KeyError, TypeError) as error:
                st.error(f'The prospective comparison could not be displayed: {error}')
        st.subheader('Model and data integrity checks')
        audit_path = ROOT / 'reports/model-data-audit/results.json'
        if not audit_path.exists():
            st.info('No model/data audit report is available locally.')
        else:
            try:
                audit = json.loads(audit_path.read_text())
                st.dataframe(pd.DataFrame([
                    {'Check': 'Accepted visits audited', 'Recorded result': str(audit['accepted_visits'])},
                    {'Check': 'Label provenance issues', 'Recorded result': str(len(audit['label_provenance_issues']))},
                    {'Check': 'Sessions crossing splits', 'Recorded result': str(len(audit['session_split_overlap']))},
                    {'Check': 'Identical feature groups crossing splits', 'Recorded result': str(audit['cross_split_identical_feature_groups'])},
                    {'Check': 'Unique accepted capture hashes', 'Recorded result': str(audit['accepted_capture_hashes_unique'])},
                    {'Check': 'Independent packet sample matches', 'Recorded result':
                     f"{sum(row['matches'] for row in audit['packet_checks'])}/{len(audit['packet_checks'])}"}
                ]), hide_index=True, width='stretch')
                st.write(f"Real-label validation accuracy: **{audit['baseline_validation_accuracy']:.1%}**")
                st.dataframe(pd.DataFrame(audit['shuffled_labels']).rename(columns={
                    'seed': 'Randomized-label seed', 'validation_accuracy': 'Validation accuracy'}),
                    hide_index=True, width='stretch')
                for limitation in audit['limitations']:
                    st.caption(limitation)
            except (OSError, ValueError, KeyError, TypeError) as error:
                st.error(f'The integrity audit could not be displayed: {error}')

with method:
    st.subheader('Traffic → metadata → model → comparison')
    st.write('1. Keep only accepted captures and verify their hashes.\n'
             '2. Remove plaintext CONNECT exchanges and retain TCP payload sizes, directions, and timing.\n'
             '3. Build 107 numerical features; labels, dates, addresses, ports, and hostnames are excluded.\n'
             '4. Tune a 300-tree Random Forest on validation data.\n'
             '5. Apply bounded per-flow/direction delays and test original versus retrained classifiers.')
    st.subheader('Limits of this experiment')
    for limitation in report['limitations']:
        st.write('• ' + limitation)
    if not hosted:
        st.caption('A fresh controlled capture can be classified with the CLI predict command. '
                   'The replay above is a demonstration of saved data, not a fresh visit.')
