set minimum-version := '1.58.0'
set script-interpreter := ['bash', '-euo', 'pipefail']

# Main's gate, extended with the adopted profiles.
check: lint types rules lock format dependencies test spell stdlib-shadow dep-audit shell-check console-check blueprint

# Release adds the complete unittest entrypoint to the regular gate.
check-all: check
    uv run --locked python -m unittest discover -s tests

release-check: check-all

[script]
lint:
    uv tool run "ruff@$(just pin ruff)" check

[script]
types:
    project_python=$(uv run --locked python -c 'import sys; print(sys.executable)')
    uv tool run --from "pyrefly@$(just pin pipx:pyrefly)" pyrefly check --python-interpreter-path "$project_python"

rules:
    PYTHONPATH=src uv tool run --from "import-linter@$(just pin pipx:import-linter)" lint-imports
    uv run --locked python -m unittest discover -s tests -p test_rules.py

lock:
    uv lock --check

[script]
format:
    uv tool run "ruff@$(just pin ruff)" format --check

dependencies:
    uv run --locked deptry .

test:
    uv run --locked pytest --cov=delegate --cov-report=term-missing

spell:
    uv run --locked codespell

stdlib-shadow:
    uv run --locked python -m blueprint.stdlib_shadow

dep-audit:
    uv run --locked python -m blueprint.dep_audit

shell-check:
    git ls-files -z '*.sh' | xargs -0 shfmt -d
    git ls-files -z '*.sh' | xargs -0 shellcheck
    bats tests/shell

blueprint:
    uv run --locked blueprint check --repo . --brief

# One source for tool versions, including callers outside mise's activation.
[private]
pin tool:
    @python3 -c "import sys, tomllib; print(tomllib.load(open('.config/mise.toml', 'rb'))['tools'][sys.argv[1]])" {{ quote(tool) }}

# Ignore user/system tool selections when installing this repo's exact lock.
tools:
    mise trust --yes .config/mise.toml
    MISE_IGNORED_CONFIG_PATHS="$HOME/.config/mise" MISE_SYSTEM_CONFIG_FILE=/nonexistent/mise/config.toml mise install --locked

# Main's console, verified without rewriting the committed bundle.
[script]
console-check:
    cd console || exit
    pnpm install --frozen-lockfile
    pnpm exec tsc --noEmit
    pnpm exec vitest run
    artifact_dir=$(mktemp -d "${TMPDIR:-/tmp}/delegate-console.XXXXXX")
    trap 'rm -rf "$artifact_dir"' EXIT
    pnpm exec vite build --emptyOutDir --outDir "$artifact_dir"
    diff -ru dist "$artifact_dir"
