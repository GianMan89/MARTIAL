"""Offline MARTIAL S6 review and publication exports. Run from the repo root."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import itertools
import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

MODELS = ('deepseek_v4_flash', 'gemma4_31b', 'qwen35_9b')
CONDITIONS = tuple(f'S{i}' for i in range(7))
FIELDS = ['artifact_id', 'condition', 'optimizer', 'repetition', 'parent_artifact_id',
          'selected_candidate', 'retained_initial', 'words', 'sha256', 'file']
REFERENCE_FILES = ('questions', 'criteria', 'error_checks', 'local_error_conditions',
                   'acceptable_alternatives', 'sources')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def aid(condition, optimizer, repetition):
    return f'{condition}_r{repetition:02d}' if condition in ('S0', 'S5') else f'{condition}_{optimizer}_r{repetition:02d}'


def answer_path(root, condition, optimizer, target, repetition, question):
    return root / 'evaluations/test' / aid(condition, optimizer, repetition) / target / 'answers' / f'{question}.json'


def require(test, message):
    if not test:
        raise ValueError(message)


def open_new_zip(path):
    require(path.suffix.lower() == '.zip', 'Output must be a ZIP file.')
    path.parent.mkdir(parents=True, exist_ok=True)
    return ZipFile(path, 'x', compression=ZIP_DEFLATED, compresslevel=6)


def text_bytes(path):
    # Match the runner's canonical UTF-8 text and existing manifest hashes.
    return path.read_text(encoding='utf-8').encode('utf-8')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def record_info(root, condition, optimizer, target, repetition, question):
    path = answer_path(root, condition, optimizer, target, repetition, question)
    if not path.is_file():
        return path, None
    record = read_json(path)
    expected = dict(artifact_id=aid(condition, optimizer, repetition), condition=condition,
                    target=target, repetition=repetition, question_id=question, phase='test')
    require(not record.get('mock') and all(record.get(k) == v for k, v in expected.items()),
            f'Answer identity mismatch: {path}')
    return path, record


def score(record):
    s = (record or {}).get('score') or {}
    return s.get('criterion_score') if s.get('scoreable') else None


def outcome(s6, s4):
    a, b = score(s6), score(s4)
    if a is None or b is None:
        return 'missing_or_unscorable'
    if abs(a-b) < 1e-12:
        return 'unchanged'
    return 'higher' if a > b else 'lower'


def review(study, baseline, out, n_cases):
    # Use the installed exporter's sanitization for JSON and source-text copies.
    from martial.followup_reporting import _payload, _sanitized
    plan = read_json(study / 'test_plan.json')
    expected = set(itertools.product(MODELS, MODELS, range(1, 4)))
    cells = sorted((c['optimizer'], c['target'], c['repetition']) for c in plan['cells'] if c['condition'] == 'S6')
    require(not plan.get('mock') and len(cells) == 27 and set(cells) == expected,
            'Expected a real S6 test plan with all 27 configurations.')
    questions = {q['question_id']: q for q in plan['questions']}
    require(len(questions) == 190, 'Expected 190 final-test questions.')
    require(27 <= n_cases <= 27 * len(questions), 'Case count must be between 27 and 5130.')
    require(all((study/'evaluations/test'/aid('S6', o, r)/t/'summary.json').is_file() for o,t,r in cells),
            'At least one final-test cell is unfinished. Run this after testing has finished.')
    # Allocate evenly across optimizer/target/repetition cells. Within each,
    # spread observations over scenario/stage strata and observed score outcomes.
    # Missing/unscorable answers are retained, not treated as zero.
    rng = random.Random(2027)
    extra = set(rng.sample(cells, n_cases % len(cells)))
    base = n_cases // len(cells)
    picked = []
    for o,t,r in cells:
        strata = defaultdict(list)
        for qid, q in sorted(questions.items()):
            _, a = record_info(study, 'S6', o,t,r,qid)
            _, b = record_info(baseline, 'S4', o,t,r,qid)
            strata[(q['case_id'], q['stage'])].append((qid, outcome(a,b)))
        keys = sorted(strata)
        rng.shuffle(keys)
        counts = Counter()
        quota = base + ((o,t,r) in extra)
        for _ in range(quota):
            keys = [key for key in keys if strata[key]]
            require(bool(keys), 'Insufficient questions for sampling quota.')
            key = keys.pop(0)
            candidates = strata[key]
            # Prefer underrepresented observed outcomes within this stratum.
            least = min(counts[label] for _, label in candidates)
            item = rng.choice([item for item in candidates if counts[item[1]] == least])
            candidates.remove(item)
            qid, label = item
            counts[label] += 1
            picked.append((o,t,r,qid,label))
            if candidates:
                keys.append(key)
    seen_files = set()
    cases = []
    used_questions = set()
    used_scenarios = set()
    with open_new_zip(out) as z:
        for index, (o,t,r,qid,label) in enumerate(picked,1):
            q = questions[qid]
            used_questions.add(qid)
            used_scenarios.add(q['case_id'])
            entry = {'case': f'Q{index:03d}', 'optimizer':o, 'target':t, 'repetition':r,
                     'question_id':qid, 'scenario':q['case_id'], 'stage':q['stage'],
                     'S6_vs_S4_stratum':label, 'records':[]}
            for c in CONDITIONS:
                root = study if c == 'S6' else baseline
                p, data = record_info(root,c,o,t,r,qid)
                prefix = 'study' if c == 'S6' else 'historical_baseline'
                name = f'{prefix}/{p.relative_to(root).as_posix()}'
                info = {'condition':c, 'artifact_id':aid(c,o,r), 'answer_file':name if data is not None else None,
                        'present':data is not None}
                if data is not None:
                    info.update(candidate_id=data.get('candidate_id'),
                                generation_status=data.get('generation_status'), judge_status=data.get('judge_status'),
                                scoreable=(data.get('score') or {}).get('scoreable'), criterion_score=score(data),
                                fully_correct=(data.get('score') or {}).get('fully_correct'),
                                source_fidelity_error=(data.get('score') or {}).get('source_fidelity_error'),
                                reused_from=data.get('reused_from'))
                    if name not in seen_files:
                        z.writestr(name,_payload(p)); seen_files.add(name)
                entry['records'].append(info)
            cases.append(entry)
        # Same frozen reference objects and scenario packets as the study.
        for stem in REFERENCE_FILES:
            p = study / 'inputs/data/reference' / f'{stem}.jsonl'
            records = [json.loads(line) for line in p.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
            lines = [json.dumps(_sanitized(x),ensure_ascii=False,allow_nan=False) for x in records if x.get('question_id') in used_questions]
            z.writestr(f'reference/{stem}.jsonl', '\n'.join(lines) + ('\n' if lines else ''))
        for scenario in sorted(used_scenarios):
            p = study/'inputs/data/model_input/packets'/f'{scenario}.md'
            z.writestr(f'inputs/data/model_input/packets/{scenario}.md', _payload(p))
        manifest = {'method':'Retrospective diagnostic sample; fixed seed 2027, equal quotas by optimizer/target/repetition, spread across scenario/stage strata and observed S6/S4 criterion-score outcomes. No missing scores imputed. Not a representative estimate or new inferential evaluation.',
                    'cases_requested':n_cases, 'cases':cases, 'unique_answer_files':len(seen_files),
                    'missing_matched_records':sum(not row['present'] for c in cases for row in c['records'])}
        z.writestr('selection.json', json.dumps(_sanitized(manifest),ensure_ascii=False,indent=2,allow_nan=False)+'\n')
        z.writestr('README.txt','Diagnostic review of saved test outputs. See selection.json for matched S0-S6 records and explicit missing records. Answer JSONs contain saved answers, scores and judgements. Shared S0/S5 records are stored only once when reused. No API calls were made.\n')
    print(f'{out}: {len(cases)} matched cases across {len(cells)} cells; {len(seen_files)} unique answer files; {manifest["missing_matched_records"]} missing matched records.')


def skills(study, baseline, root, out):
    # Preserve the existing S1-S4 publication records. Overlay only S6 and metadata.
    skill_root = root / 'skills'
    manifest_path = skill_root / 'manifest.csv'
    with manifest_path.open(encoding='utf-8-sig',newline='') as f:
        reader = csv.DictReader(f)
        fields = list(reader.fieldnames or [])
        rows = list(reader)
    require(set(FIELDS) <= set(fields), 'Existing skills/manifest.csv has an unexpected schema.')
    old = [row for row in rows if row['condition'] != 'S6']
    expected_old = {aid(c,o,r) for c,o,r in itertools.product(('S1','S2','S3','S4'),MODELS,range(1,4))}
    require(len(old)==36 and {row['artifact_id'] for row in old}==expected_old,
            'Expected the previous 36 published S1-S4 skill records.')
    for row in old:
        rel = Path(row['file'])
        p = (skill_root / rel).resolve()
        require(p.is_relative_to(skill_root.resolve()) and digest(text_bytes(p)) == row['sha256'],
                f'Existing published skill does not match manifest: {row["artifact_id"]}')
    existing_s6 = {row['artifact_id']:row for row in rows if row['condition']=='S6'}
    new_rows = []
    payloads = {}
    for o,r in itertools.product(MODELS,range(1,4)):
        sid = aid('S6',o,r)
        parent = aid('S2',o,r)
        directory = study/'artifacts'/sid
        meta = read_json(directory/'artifact.json')
        state = read_json(study/'sessions'/sid/'state.json')
        selection = read_json(study/'selections'/f'{sid}.json')
        cid = selection['chosen_candidate_id']
        require(isinstance(cid,str) and cid.startswith('c') and cid[1:].isdigit(),f'Invalid selected candidate: {sid}')
        require(not meta.get('mock') and not selection.get('mock') and state.get('status')=='complete' and
                state.get('seed_artifact_id')==parent and meta.get('parent_artifact_id')==parent and
                meta.get('candidate_id')==cid and meta.get('artifact_id')==sid and meta.get('condition')=='S6' and
                meta.get('optimizer')==o and meta.get('repetition')==r, f'Invalid selection provenance: {sid}')
        data = text_bytes(directory/'skill.md')
        chosen = text_bytes(study/'sessions'/sid/'candidates'/cid/'skill.md')
        seed = text_bytes(baseline/'artifacts'/parent/'skill.md')
        require(data == chosen and seed == text_bytes(study/'sessions'/sid/'revisions/r000.md'), f'Skill/candidate/seed mismatch: {sid}')
        words = len(data.decode('utf-8').split())
        require(0 < words <= 1200, f'Invalid selected skill length: {sid}')
        rel = f'selected/{sid}/SKILL.md'
        row = dict(artifact_id=sid,condition='S6',optimizer=o,repetition=r,parent_artifact_id=parent,
                   selected_candidate=cid,retained_initial=str(data==seed),words=words,sha256=digest(data),file=rel)
        if sid in existing_s6:
            require(existing_s6[sid]['sha256']==row['sha256'],f'Conflicting published S6 skill: {sid}')
        destination = skill_root/rel
        require(not destination.exists() or text_bytes(destination)==data,f'Conflicting destination: {destination}')
        new_rows.append(row)
        payloads[f'skills/{rel}']=data
    merged = old+new_rows
    stream = io.StringIO(newline='')
    writer=csv.DictWriter(stream,fieldnames=fields,lineterminator='\n')
    writer.writeheader(); writer.writerows(merged)
    unique=len({r['sha256'] for r in merged})
    retained=sum(str(r['retained_initial']).lower()=='true' for r in merged)
    readme=f'''# MARTIAL experimental skill artifacts

This directory contains the effective initial (S1/S2) and validation-selected (S3/S4/S6) Markdown skills from the MARTIAL study. There are 18 initial and 27 selected artifacts, comprising {unique} distinct texts. {retained} selected artifacts retain their initial skill; these are intentionally preserved as separate condition records.

`initial/` contains the unoptimized skills (with bounded construction correction where applicable). `selected/` contains the exact frozen texts selected on the validation set. S0 and S5 have no generated skill. `manifest.csv` maps each artifact to its condition, optimizer, repetition, parent and selected candidate; SHA-256 identifies the exact archived UTF-8 text. No intermediate revisions, answers, raw API journals, credentials or human ratings are included. The S6 artifacts are the validation-selected texts from the mandatory-consultation condition.

The skills are experimental research artifacts, not independently validated doctrine, instructions approved for operational use, or a demonstration of safe military decision-making. Source attribution and dataset terms are documented in the repository's `NOTICE` and `docs/SOURCES.md`. Review organisational public-release requirements before publishing. The benchmark and experiment code are available at https://github.com/GianMan89/MARTIAL.
'''
    with open_new_zip(out) as z:
        for name,data in payloads.items(): z.writestr(name,data)
        z.writestr('skills/manifest.csv',stream.getvalue().encode('utf-8'))
        z.writestr('skills/README.md',readme.encode('utf-8'))
    print(f'{out}: 9 S6 selected skills; merged manifest with {len(merged)} records. Existing S1-S4 skill files are not included or modified.')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    commands=p.add_subparsers(dest='command',required=True)
    for cmd in ('review','skills'):
        sub=commands.add_parser(cmd)
        sub.add_argument('--study',type=Path,default=Path('runs/doctrine_required_all'))
        sub.add_argument('--baseline-study',type=Path,default=Path('runs/ml4d'))
        sub.add_argument('--out',type=Path,required=True)
        if cmd=='review': sub.add_argument('--cases',type=int,default=300)
        else: sub.add_argument('--repo',type=Path,default=Path('.'))
    args=p.parse_args()
    if args.command=='review': review(args.study,args.baseline_study,args.out,args.cases)
    else: skills(args.study,args.baseline_study,args.repo,args.out)


if __name__=='__main__': main()
