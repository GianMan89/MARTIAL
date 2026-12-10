"""Answer-free MARTIAL S6 quantitative export. Run from the MARTIAL root."""
import argparse
import csv
import io
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from martial.followup_reporting import (
    generate_followup_report, _load_source, _sessions, _api_usage,
    QUESTION_COLUMNS, _payload, _sanitized,
)

API_COLUMNS = "call_id attempt outcome purpose model_id artifact_id session_id candidate_id phase turn question_id time_utc cost_usd cost_source input_tokens output_tokens_including_reasoning cached_input_tokens reasoning_tokens_subset request_latency_seconds mock".split()
STATE_KEYS = "session_id condition optimizer repetition seed_artifact_id status turn revision created_utc updated_utc mock stop_reason distinct_revised_evaluations optimization_outcome".split()
READ_KEYS = "event_id event session_id condition turn policy pdf_page printed_page offset end_offset total_characters successful full_page created_utc".split()
WRITE_KEYS = "event_id event session_id condition turn policy compliant complete_fresh_pages cited_doctrine_pages doctrine_application violations created_utc".split()
PROPOSAL_KEYS = "session_id condition optimizer turn status accepted check effective_revision effective_words normalization trigger".split()
SUMMARY_KEYS = "artifact_id condition optimizer repetition candidate_id phase target judge mock n_planned n_generated n_scored n_generation_failed n_judge_failed n_unscorable stage_scores coverage selection_utility updated_at aborted n_judge_exhausted".split()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def pick(row, keys):
    return {k: row[k] for k in keys if k in row}


def csv_bytes(rows, columns):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=columns, extrasaction='ignore')
    writer.writeheader()
    for row in rows:
        writer.writerow(_sanitized(pick(row, columns)))
    return stream.getvalue().encode('utf-8-sig')


def export(study, baseline, out):
    study, baseline, out = (p.resolve() for p in (study, baseline, out))
    if out.suffix.lower() != '.zip' or out.exists():
        raise ValueError('Choose a new ZIP filename.')
    metadata = read(study / 'followup.json')
    states = _sessions(study, metadata)
    if metadata.get('mock') or len(states) != 9 or any(s.get('condition') != 'S6' or s.get('status') != 'complete' for s in states):
        raise ValueError('Expected nine completed real S6 optimization sessions.')
    if any(not (study/'selections'/f"{s['session_id']}.json").is_file() for s in states):
        raise ValueError('Validation selection is not complete.')
    plan = read(study/'test_plan.json')
    cells = plan['cells']
    if len(cells) != 27 or any(c['condition'] != 'S6' for c in cells) or len(plan['questions']) != 190:
        raise ValueError('Expected 27 S6 test cells and 190 questions.')
    for c in cells:
        summary = study/'evaluations/test'/c['artifact_id']/c['target']/'summary.json'
        if not summary.is_file() or read(summary).get('aborted'):
            raise ValueError(f'Unfinished test cell: {summary}')
    report = generate_followup_report(study, baseline_study=baseline, bootstrap=2000)
    rows, _, warnings = _load_source(study, 'current', {'S6'})
    test = [r for r in rows if r['phase'] == 'test']
    if len(test) != 5130 or any(not r['answer_present'] or (r['judge_status'] == 'pending' and r.get('generation_status') != 'failed') for r in test):
        raise ValueError('Expected 5,130 saved terminal test answer records. Finish or inspect testing first.')
    usage, duplicates = _api_usage(study, states)
    # Explicit metadata projections: no state messages, transcripts, answer text,
    # raw judging responses, source packets, skill drafts or API request bodies.
    session_data, selections, reads, writes, proposals, summaries = [], [], [], [], [], []
    for s in states:
        sid = s['session_id']
        directory = study/'sessions'/sid
        state = pick(s, STATE_KEYS)
        state['candidates'] = []
        for c in s['candidates']:
            candidate = pick(c, ['candidate_id','revision','status','evaluate_turn','evaluation_trigger'])
            candidate['summary'] = pick(c.get('summary', {}), SUMMARY_KEYS)
            state['candidates'].append(candidate)
        session_data.append(state)
        selection = read(study/'selections'/f'{sid}.json')
        clean = pick(selection, ['session_id','target','chosen_candidate_id','rule','created_utc','mock'])
        clean['candidates'] = []
        for c in selection['candidates']:
            candidate = pick(c, ['candidate_id','artifact_id','revision','skill_words'])
            candidate['summary'] = pick(c.get('summary', {}), SUMMARY_KEYS)
            clean['candidates'].append(candidate)
        selections.append(clean)
        for folder, keys, records in [('doctrine_reads',READ_KEYS,reads), ('doctrine_writes',WRITE_KEYS,writes), ('proposals',PROPOSAL_KEYS,proposals)]:
            for path in sorted((directory/folder).glob('*.json')):
                records.append({'session_id':sid, **pick(read(path),keys)})
    for p in sorted((study/'evaluations').glob('*/*/*/summary.json')):
        s = read(p)
        if s.get('condition') == 'S6':
            summaries.append(pick(s, SUMMARY_KEYS))
    out.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(out, 'x', ZIP_DEFLATED, compresslevel=9) as z:
        def put(name, data):
            z.writestr(name, json.dumps(_sanitized(data), ensure_ascii=False, indent=2, allow_nan=False)+'\n')
        for p in report['paths'].values():
            p = Path(p)
            z.writestr('reports/followup/'+p.name, _payload(p))
        z.writestr('question_scores_all_S6_phases.csv', csv_bytes(rows, QUESTION_COLUMNS))
        z.writestr('api_usage.csv', csv_bytes(usage, API_COLUMNS))
        for name, data in [('sessions', session_data), ('selections', selections), ('doctrine_reads', reads), ('doctrine_writes', writes), ('proposals', proposals), ('evaluation_summaries', summaries)]:
            put(name+'.json', data)
        for name in ('config.yaml','models.yaml','split.json','followup.json','manifest.json'):
            if (study/name).is_file():
                z.writestr('metadata/'+name, _payload(study/name))
        put('compact_manifest.json', {'report_status':report['status'], 'coverage':report['coverage'],
            's6_score_rows':len(rows), 's6_test_rows':len(test), 'api_usage_rows':len(usage),
            'duplicate_api_outcomes':duplicates, 'warnings':warnings,
            'note':'Question-level numeric scores and accounting only. Historical S2/S4 test scores are in reports/followup; S0-S5 remain in the original study export. No raw answers, judge texts, full API journals or skills included.'})
    print(f'{out} ({out.stat().st_size/1024**2:.2f} MiB)')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--study', type=Path, default=Path('runs/doctrine_required_all'))
    parser.add_argument('--baseline-study', type=Path, default=Path('runs/ml4d'))
    parser.add_argument('--out', type=Path, default=Path('exports/MARTIAL_S6_compact_results.zip'))
    args = parser.parse_args()
    export(args.study, args.baseline_study, args.out)
