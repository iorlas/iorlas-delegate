# Stored activity redaction

`delegate.activity.redact` removes sensitive assignments/flags, Bearer values and recognizable hf_/sk- tokens.
It is best effort, not a detector for arbitrary secrets. Activity persistence and JSON readers share it;
full vendor transcripts, result answers and other logs are outside this activity-only change.

Existing files remain on disk. The owner can stop active workers, secure an offline backup, then run the following
from the repository against an explicitly selected registry root (see [Registry and evidence](integrations.md#registry-and-evidence)).
This rewrites only `sessions/*/*/activity.jsonl` atomically; malformed or torn JSON aborts that file before writing.
No real registry was inspected or scrubbed during implementation.

```bash
PYTHONPATH=src uv run --locked python - /ABSOLUTE/REGISTRY/ROOT <<'PY'
import json
import sys
from pathlib import Path
from atomic_io import atomic_write_text
from delegate.activity import redact_record

for activity_path in Path(sys.argv[1]).glob("sessions/*/*/activity.jsonl"):
    rows = [redact_record(json.loads(line)) for line in activity_path.read_text().splitlines()]
    atomic_write_text(activity_path, "".join(json.dumps(row) + "\n" for row in rows))
PY
```
