#!/usr/bin/env python3
"""Sync complete reviewed batches from immutable local Overleaf snapshots.

Configuration supplies source roots, snapshot inventory, explicit batch aliases,
and known split counts. No network access or Overleaf writes are performed here.
"""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import shutil
import unicodedata


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def match_batch(label, batches, aliases):
    label = unicodedata.normalize('NFKC', label)
    for name in sorted(set(batches) | set(aliases), key=lambda x: (-len(x), x)):
        # Keep -01 distinct from its parent batch; allow review/person suffixes.
        if re.search(r'(?<![A-Za-z0-9])' + re.escape(name) + r'(?![0-9]|-\d)', label):
            return aliases.get(name, name)
    return None


def build_plan(config):
    target = Path(config['target'])
    batches = {p.name for p in target.iterdir() if p.is_dir()}
    aliases = config.get('aliases', {})
    if set(aliases.values()) - batches:
        raise ValueError('Alias destination must already exist')
    expected = defaultdict(dict)
    warnings = []
    for root in config['pdf_roots']:
        for p in sorted(Path(root).rglob('*')):
            if p.suffix.lower() != '.pdf' or not p.is_file():
                continue
            batch = match_batch(p.parent.name, batches, aliases)
            if batch is None:
                warnings.append({'kind': 'unmapped_pdf', 'path': str(p)})
                continue
            previous = expected[batch].get(p.stem)
            if previous and digest(Path(previous)) != digest(p):
                raise ValueError(f'Different PDFs share identity: {batch}/{p.stem}')
            expected[batch][p.stem] = str(p)
    all_stems = {stem for docs in expected.values() for stem in docs}
    reviewed = defaultdict(lambda: defaultdict(list))
    problems = defaultdict(list)
    inventory = json.loads(Path(config['inventory']).read_text())
    confirmed = {unit: set(paths) for unit, paths in config.get('reviewed_files', {}).items()}
    for project in inventory:
        unit = project['unit']
        for entry in project['files']:
            path = Path(entry['path'])
            in_reviewed_directory = '已审核' in path.parts[:-1]
            explicitly_reviewed = entry['path'] in confirmed.get(unit, set())
            if path.suffix.lower() != '.tex' or not (in_reviewed_directory or explicitly_reviewed):
                continue
            batch = match_batch(str(path.parent), batches, aliases)
            if batch is None:
                warnings.append({'kind': 'unmapped_reviewed', 'unit': unit, 'path': str(path)})
                continue
            name = unicodedata.normalize('NFKC', path.name)
            matches = [s for s in all_stems if re.search(re.escape(s) + r'(?![0-9])', name)]
            if len(matches) != 1 or matches[0] not in expected[batch]:
                problems[batch].append({'kind': 'unmatched_tex', 'unit': unit, 'path': str(path)})
                continue
            stem = matches[0]
            part_match = re.search(re.escape(stem) + r'.*?_part(\d+)(?!\d)', name, re.I)
            part = int(part_match.group(1)) if part_match else None
            canonical = stem + (f'_part{part}' if part else '') + '.tex'
            source = Path(config['snapshots']) / unit / path
            if source.is_symlink() or not source.is_file():
                raise ValueError(f'Invalid snapshot file: {source}')
            data = source.read_bytes()
            oid = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
            if oid != entry['oid']:
                raise ValueError(f'Snapshot changed: {source}')
            reviewed[batch][stem].append({
                'unit': unit, 'overleaf_path': str(path), 'commit': project['commit'],
                'review_basis': 'directory' if in_reviewed_directory else 'user_confirmation',
                'git_blob': oid, 'source': str(source), 'name': canonical, 'part': part,
                'sha256': hashlib.sha256(data).hexdigest(), 'pdf': expected[batch][stem],
            })
    results = []
    for batch in sorted(batches - set(aliases)):
        docs = expected[batch]
        files = []
        missing = []
        issues = list(problems[batch])
        covered = 0
        for stem in sorted(docs):
            candidates = reviewed[batch][stem]
            if not candidates:
                missing.append({'pdf': docs[stem], 'reason': 'no_reviewed_tex'})
                continue
            by_part = defaultdict(list)
            for f in candidates:
                by_part[f['part']].append(f)
            if any(len({f['sha256'] for f in group}) > 1 for group in by_part.values()):
                issues.append({'kind': 'conflicting_versions', 'stem': stem})
                continue
            split_count = config.get('split_counts', {}).get(stem)
            if None in by_part and len(by_part) > 1:
                issues.append({'kind': 'full_and_split_versions', 'stem': stem})
                continue
            if None not in by_part:
                if not split_count or split_count < 2 or set(by_part) != set(range(1, split_count + 1)):
                    missing.append({'pdf': docs[stem], 'reason': 'incomplete_or_unknown_split',
                                    'parts': sorted(by_part), 'expected_parts': split_count})
                    continue
            covered += 1
            # Identical copies are deduplicated; original paths remain in the manifest.
            for group in by_part.values():
                f = dict(group[0])
                f['copies'] = [{'unit': x['unit'], 'path': x['overleaf_path']} for x in group]
                destination = target / batch / f['name']
                f['destination'] = str(destination)
                if destination.is_symlink() or (destination.exists() and (
                        not destination.is_file() or digest(destination) != f['sha256'])):
                    issues.append({'kind': 'destination_conflict', 'path': str(destination)})
                files.append(f)
        complete = bool(docs) and covered == len(docs) and not issues and not missing
        results.append({'batch': batch, 'pdf_count': len(docs), 'reviewed_pdf_count': covered,
                        'tex_count': len(files), 'complete': complete, 'missing': missing,
                        'issues': issues, 'files': files})
    return {'projects': [{'unit': x['unit'], 'commit': x['commit']} for x in inventory],
            'aliases': aliases, 'warnings': warnings, 'batches': results}


def apply_plan(plan):
    selected = [b for b in plan['batches'] if b['complete']]
    # Preflight every eligible batch before writing any files.
    for batch in selected:
        for f in batch['files']:
            source, dest = Path(f['source']), Path(f['destination'])
            if digest(source) != f['sha256']:
                raise ValueError(f'Snapshot changed: {source}')
            if dest.is_symlink() or (dest.exists() and digest(dest) != f['sha256']):
                raise ValueError(f'Destination changed: {dest}')
    copied = 0
    for batch in selected:
        for f in batch['files']:
            dest = Path(f['destination'])
            if not dest.exists():
                created = False
                try:
                    with Path(f['source']).open('rb') as src, dest.open('xb') as out:
                        created = True
                        shutil.copyfileobj(src, out)
                except Exception:
                    # A partial write is not a completed artifact.
                    if created and dest.is_file() and not dest.is_symlink():
                        dest.unlink()
                    raise
                copied += 1
            if digest(dest) != f['sha256']:
                raise ValueError(f'Copy verification failed: {dest}')
    return {'complete_batches': len(selected), 'files': sum(b['tex_count'] for b in selected),
            'copied': copied}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    plan = build_plan(json.loads(args.config.read_text()))
    if args.apply:
        plan['result'] = apply_plan(plan)
    args.report.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(plan.get('result', {'complete_batches': sum(b['complete'] for b in plan['batches'])}), ensure_ascii=False))


if __name__ == '__main__':
    main()
