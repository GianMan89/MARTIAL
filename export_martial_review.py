"""Export the preselected, matched qualitative-review cases from MARTIAL.
Standard library only. No inference, network access, or study modification.
"""
import argparse
import json
import math
import zipfile
from pathlib import Path

SELECTION = Path(__file__).with_name('review_selection.json')
REFERENCE_FILES = ('questions.jsonl', 'criteria.jsonl', 'error_checks.jsonl',
                   'local_error_conditions.jsonl', 'acceptable_alternatives.jsonl', 'sources.jsonl')


def export(study, output, selection):
    study = Path(study).resolve()
    output = Path(output).resolve()
    if output.is_relative_to(study):
        raise ValueError('The output must be outside the study directory.')
    cases = selection['cases']
    failures = selection['additional_failed_judgements']
    paths = set()
    # Validate every selected record before starting the archive.
    for case in cases:
        for record in case['records']:
            path = record['answer_file']
            paths.add(path)
            if record['reused_from']:
                paths.add(record['reused_from'])
            a = json.loads((study / path).read_text(encoding='utf-8-sig'))
            for key in ('question_id', 'target', 'repetition'):
                if str(a[key]) != str(case[key]):
                    raise ValueError(f'{path}: {key} does not match selection')
            if a.get('condition') != record['condition'] or a.get('mock') is not False:
                raise ValueError(f'{path}: unexpected condition or mock result')
            score = a.get('score') or {}
            if not score.get('scoreable') or not math.isclose(float(score['criterion_score']), record['criterion_score'], abs_tol=1e-9):
                raise ValueError(f'{path}: score does not match frozen report')
            for key in ('fully_correct', 'has_error', 'source_fidelity_error'):
                if score.get(key) != record[key]:
                    raise ValueError(f'{path}: {key} does not match frozen report')
    for f in failures:
        path = f['answer_file']
        paths.add(path)
        a = json.loads((study / path).read_text(encoding='utf-8-sig'))
        if a.get('judge_status') != 'failed' or a.get('generation_status') != 'succeeded' or a.get('mock') is not False:
            raise ValueError(f'{path}: expected a completed generation with failed judging')
    questions = {c['question_id'] for c in cases + failures}
    scenarios = {c['scenario'] for c in cases + failures}
    reference = study / 'inputs/data/reference'
    refs = {}
    for name in REFERENCE_FILES:
        with (reference / name).open(encoding='utf-8-sig') as f:
            refs[name] = [row for line in f if line.strip()
                          for row in [json.loads(line)] if row.get('question_id') in questions]
    found = {row['question_id'] for row in refs['questions.jsonl']}
    if found != questions:
        raise ValueError(f'Missing reference questions: {sorted(questions-found)}')
    packets = {f'inputs/data/model_input/packets/{s}.md' for s in scenarios}
    for path in paths | packets:
        p = (study / path).resolve()
        p.relative_to(study)
        if not p.is_file():
            raise FileNotFoundError(p)
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_name(output.name + '.tmp')
    try:
        with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            z.writestr('selection.json', json.dumps(selection, indent=2, ensure_ascii=False))
            for path in sorted(paths | packets):
                z.write(study / path, arcname=path)
            for name, rows in refs.items():
                z.writestr('reference/' + name, ''.join(json.dumps(row, ensure_ascii=False)+'\n' for row in rows))
            z.writestr('README.txt', 'Fixed retrospective diagnostic sample; not a representative sample or an independent test. See selection.json for the sampling rules, six-condition links and diagnostic failures. Raw selected answer records preserve the saved model answers, judge verdicts, scores, attempts and reuse links. Scenario packets are stored once. No API journal or credentials are included. Keep this review archive separate from public-release artifacts.\n')
        tmp.replace(output)
    finally:
        if tmp.exists():
            tmp.unlink()
    print(f'Created {output}: {len(cases)} matched cases, {len(failures)} judge-failure diagnostics, {len(paths)} answer files, {len(packets)} scenario packets; {output.stat().st_size/1024/1024:.2f} MiB.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--study', default='runs/ml4d')
    parser.add_argument('--out', default='MARTIAL_targeted_review.zip')
    args = parser.parse_args()
    selection = json.loads(SELECTION.read_text(encoding='utf-8'))
    if len(selection['cases']) != 100:
        raise ValueError('Expected the fixed 100-case final-study selection.')
    export(args.study, args.out, selection)
