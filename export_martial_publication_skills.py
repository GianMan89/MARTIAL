"""Export the frozen initial and selected MARTIAL skills for publication.
Run from the repository root. Reads the existing expert-review export only.
No API calls, no modifications to study data, no Git operations.
"""
import argparse
import csv
import hashlib
import io
import re
import zipfile
from pathlib import Path


def export(study, output):
    review = (Path(study) / 'expert_review').resolve()
    output = Path(output).resolve()
    with (review / 'analyst' / 'skill_catalog.csv').open(encoding='utf-8-sig', newline='') as f:
        records = sorted((r for r in csv.DictReader(f) if r['source_kind'] in ('seed', 'selected')), key=lambda r: r['artifact_id'])
    if not records:
        raise ValueError('No initial or selected skills in the expert-review catalog.')
    catalog = {r['artifact_id']: r for r in records}
    if len(catalog) != len(records):
        raise ValueError('Duplicate artifact identifiers.')
    items = []
    manifest = []
    for r in records:
        aid = r['artifact_id']
        initial = r['source_kind'] == 'seed'
        if not re.fullmatch(r'[A-Za-z0-9_-]+', aid) or r['condition'] not in (('S1', 'S2') if initial else ('S3', 'S4')):
            raise ValueError(f'Invalid artifact: {aid}')
        if r['mock'].lower() != 'false':
            raise ValueError('Refusing to publish mock-study skills.')
        source = (review / r['review_file']).resolve()
        source.relative_to(review)
        raw = source.read_bytes()
        words = len(raw.decode('utf-8-sig').split())
        if words != int(r['words']):
            raise ValueError(f'Word-count discrepancy: {aid}')
        parent = r['parent_artifact_id']
        if not initial and (parent not in catalog or catalog[parent]['source_kind'] != 'seed'):
            raise ValueError(f'Missing initial parent: {aid}')
        path = f"{'initial' if initial else 'selected'}/{aid}/SKILL.md"
        items.append(('skills/' + path, raw))
        manifest.append(dict(artifact_id=aid, condition=r['condition'], optimizer=r['optimizer'], repetition=r['repetition'], parent_artifact_id=parent, selected_candidate=r['candidate_id'], retained_initial=(catalog[parent]['skill_id'] == r['skill_id'] if parent else ''), words=words, sha256=hashlib.sha256(raw).hexdigest(), file=path))
    initial_count = sum(r['source_kind'] == 'seed' for r in records)
    selected_count = len(records) - initial_count
    distinct_count = len({r['sha256'] for r in manifest})
    retained_count = sum(r['retained_initial'] is True for r in manifest)
    if initial_count != selected_count:
        raise ValueError('Initial and selected artifact counts differ; check study completion.')
    readme = f'''# MARTIAL experimental skill artifacts

This directory contains the effective initial (S1/S2) and validation-selected (S3/S4) Markdown skills from the completed MARTIAL study. There are {initial_count} initial and {selected_count} selected artifacts, comprising {distinct_count} distinct texts. {retained_count} selected artifacts retain their initial skill; these are intentionally preserved as separate condition records.

`initial/` contains the unoptimized skills (with bounded construction correction where applicable). `selected/` contains the exact frozen texts selected on the validation set. S0 and S5 have no generated skill. `manifest.csv` maps each artifact to its condition, optimizer, repetition, parent and selected candidate; SHA-256 identifies the exact archived UTF-8 text. No intermediate revisions, answers, raw API journals, credentials or human ratings are included. The text bytes are unchanged from the study's deduplicated expert-review export.

The skills are experimental research artifacts, not independently validated doctrine, instructions approved for operational use, or a demonstration of safe military decision-making. Source attribution and dataset terms are documented in the repository's `NOTICE` and `docs/SOURCES.md`. Review organisational public-release requirements before publishing. The benchmark and experiment code are available at https://github.com/GianMan89/MARTIAL.
'''
    b = io.StringIO(newline='')
    writer = csv.DictWriter(b, fieldnames=list(manifest[0]))
    writer.writeheader()
    writer.writerows(manifest)
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as z:
        for path, raw in items:
            z.writestr(path, raw)
        z.writestr('skills/manifest.csv', b.getvalue())
        z.writestr('skills/README.md', readme)
    print(f'Created {output}: {initial_count} initial, {selected_count} selected, {distinct_count} distinct skill texts.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--study', default='runs/ml4d')
    parser.add_argument('--out', default='MARTIAL_publication_skills.zip')
    args = parser.parse_args()
    export(args.study, args.out)
