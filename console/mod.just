set minimum-version := '1.58.0'
set script-interpreter := ['bash', '-euo', 'pipefail']

# Rebuild elsewhere so checking freshness never rewrites the committed bundle.
[script]
check:
    python3 check_budget.py
    pnpm install --frozen-lockfile
    pnpm exec biome ci .
    pnpm exec knip
    pnpm exec depcruise --config .dependency-cruiser.cjs src
    pnpm exec tsc --noEmit
    pnpm exec vitest run --coverage
    uv run --project .. --locked python -m blueprint.node_audit --repo .. --folder .
    artifact_dir=$(mktemp -d "${TMPDIR:-/tmp}/delegate-console.XXXXXX")
    trap 'rm -rf "$artifact_dir"' EXIT
    pnpm exec vite build --emptyOutDir --outDir "$artifact_dir"
    diff -ru dist "$artifact_dir"
