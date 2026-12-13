"""Console build and source ratchets; caps may only shrink."""

import json
from pathlib import Path

root = Path(__file__).parent
caps = json.loads((root / "budget.json").read_text())
if caps["dist_bytes"] > 510_000 or caps["production_lines"] > 2256:
    raise SystemExit("Console caps may only shrink")
source = [p for p in (root / "src").rglob("*") if p.is_file() and ".test." not in p.name and p.name != "test-setup.ts"]
actual = {
    "production_lines": sum(len(p.read_text().splitlines()) for p in source),
    "dist_bytes": sum(p.stat().st_size for p in (root / "dist").rglob("*") if p.is_file()),
}
for key, value in actual.items():
    print(f"{key}: {value} / {caps[key]}")
    if value > caps[key]:
        raise SystemExit(f"{key} budget exceeded")
