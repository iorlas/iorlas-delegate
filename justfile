# The gate: ruff + pyrefly + the structural rules test (caps, signals, ratchets). Seconds.
check: lint types rules

# check plus the whole unittest suite; release-check adds console validation before every tag.
check-all: check
    uv run --locked python -m unittest discover -s tests

# Run before bumping .claude-plugin/plugin.json and tagging: red here means no release.
release-check: check-all console-check

lint:
    #!/usr/bin/env bash
    set -euo pipefail
    uv tool run "ruff@$(just pin ruff)" check

types:
    #!/usr/bin/env bash
    set -euo pipefail
    project_python=$(uv run --locked python -c 'import sys; print(sys.executable)')
    uv tool run "pyrefly@$(just pin pipx:pyrefly)" check --python-interpreter-path "$project_python"

rules:
    PYTHONPATH=src uv tool run --from "import-linter@$(just pin pipx:import-linter)" lint-imports
    uv run --locked python -m unittest discover -s tests -p test_rules.py

# The version mise.toml pins for a tool (one source for the pins).
[private]
pin tool:
    @python3 -c "import sys, tomllib; print(tomllib.load(open('mise.toml', 'rb'))['tools'][sys.argv[1]])" {{tool}}

# Verify the console and ensure the committed bundle matches its sources.
console-check:
    cd console && pnpm install --frozen-lockfile && pnpm exec tsc --noEmit && pnpm exec vitest run && pnpm exec vite build
    git diff --exit-code -- console/dist
    test -z "$(git status --porcelain --untracked-files=all -- console/dist)"
