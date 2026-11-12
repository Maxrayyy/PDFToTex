#!/usr/bin/env python3
"""Apply a named server model profile without printing credentials."""
from pathlib import Path
import argparse
import datetime
import fcntl
import json
import os
import shlex
import tempfile

def read_env(path):
    result = {}
    for line in path.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        try:
            words = shlex.split(value, comments=True)
            result[key.strip()] = words[0] if words else ''
        except ValueError:
            continue
    return result

def resolve(value, root):
    if not isinstance(value, dict):
        return value
    path = root / value['file']
    values = json.loads(path.read_text()) if path.suffix == '.json' else read_env(path)
    return values[value['key']]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('profile', choices=['kimi', 'gpt', 'status'])
    parser.add_argument('--config-dir', type=Path, default=Path('/srv/pdftotex/data/config/model-profiles'))
    args = parser.parse_args()
    root = args.config_dir
    config = json.loads((root / 'profiles.json').read_text())
    repo = Path(config['repo'])
    if args.profile == 'status':
        state = json.loads((root / 'state.json').read_text()) if (root / 'state.json').exists() else {'active': 'unknown'}
        state['models'] = {f: {k: v for k, v in read_env(repo / f).items() if k in config['display_keys']} for f in config['profiles']['kimi']}
        print(json.dumps(state, ensure_ascii=False, indent=2))
        return
    with (root / '.switch.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        edits = []
        for relative, overrides in config['profiles'][args.profile].items():
            path = repo / relative
            before = path.read_text()
            values = {k: resolve(v, root) for k, v in overrides.items()}
            if any((k.endswith('API_KEY') and v == '' for k, v in values.items())):
                raise ValueError('Empty credential reference')
            seen = set()
            lines = []
            for line in before.splitlines():
                key = line.split('=', 1)[0].strip() if '=' in line and (not line.lstrip().startswith('#')) else None
                if key in values:
                    seen.add(key)
                    if values[key] is not None:
                        lines.append(key + '=' + shlex.quote(values[key]))
                else:
                    lines.append(line)
            for key, value in values.items():
                if key not in seen and value is not None:
                    lines.append(key + '=' + shlex.quote(value))
            edits.append((path, before, '\n'.join(lines) + '\n'))
        history = root / 'history' / datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        history.mkdir(parents=True, mode=0o700)
        for path, before, after in edits:
            backup = history / (path.parent.name + '.env')
            backup.write_text(before)
            os.chmod(backup, 0o600)
            stat = path.stat()
            fd, tmp = tempfile.mkstemp(prefix='.model-profile-', dir=path.parent)
            try:
                with os.fdopen(fd, 'w') as f:
                    f.write(after)
                os.chown(tmp, stat.st_uid, stat.st_gid)
                os.chmod(tmp, stat.st_mode & 0o777)
                os.replace(tmp, path)
            finally:
                if Path(tmp).exists():
                    Path(tmp).unlink()
        state = {'active': args.profile, 'applied_at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'takes_effect': 'new containers; existing containers are not restarted'}
        (root / 'state.json').write_text(json.dumps(state, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps(state, ensure_ascii=False))
if __name__ == '__main__':
    main()
