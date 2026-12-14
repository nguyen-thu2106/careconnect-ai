"""Check local links in the current project documentation."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    files = [ROOT / 'README.md', ROOT / 'README.vi.md', ROOT / 'SETUP.md', *sorted((ROOT / 'docs').glob('*.md'))]
    broken = []
    for path in files:
        for target in re.findall(r'!?\[[^\]]*\]\(([^)]+)\)', path.read_text(encoding='utf-8')):
            if '://' in target or target.startswith('#'):
                continue
            if not (path.parent / target.split('#')[0]).exists():
                broken.append({'file': path.relative_to(ROOT).as_posix(), 'target': target})
    result = {'status': 'failed' if broken else 'passed', 'files': len(files), 'broken': broken}
    print(json.dumps(result, indent=2))
    return bool(broken)


if __name__ == '__main__':
    raise SystemExit(main())
