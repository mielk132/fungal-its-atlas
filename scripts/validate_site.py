"""Fail a deployment if its application or inventory is missing or inconsistent."""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from test_integration import validate_inventory


def main():
    required = ['index.html', 'styles.css', 'app.js', 'config.json', 'data/inventory.json']
    missing = [name for name in required if not (ROOT / 'web' / name).is_file()]
    if missing:
        raise SystemExit('Missing web artifacts: ' + ', '.join(missing))
    errors = validate_inventory(ROOT / 'web/data/inventory.json')
    if errors:
        raise SystemExit('\n'.join(errors[:60]))
    snapshot = json.loads((ROOT / 'web/data/inventory.json').read_text())
    if not snapshot['studies']:
        raise SystemExit('No real repository records in the published artifact')
    for path in (ROOT / 'web').rglob('*'):
        if path.is_file() and path.stat().st_size >= 95_000_000:
            raise SystemExit(f'File too large for repository storage: {path.relative_to(ROOT)}')
    print(f"Validated {len(snapshot['studies']):,} sequencing studies; workflow status: {snapshot['status']}")


if __name__ == '__main__':
    main()
