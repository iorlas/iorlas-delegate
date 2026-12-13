set minimum-version := '1.58.0'
set script-interpreter := ['bash', '-euo', 'pipefail']

# Capture a fixture in an owned ab scratch tab; safe from any repo subdirectory.
[positional-arguments]
[script]
shot fixture="overview":
    fail() { echo "console shot: $*" >&2; exit 1; }
    cd {{ quote(source_directory()) }} || fail "cannot enter console directory"
    case "$1" in overview|fleet) ;; *) fail "fixture must be overview or fleet" ;; esac
    for tool in node pnpm python3 curl; do
        command -v "$tool" >/dev/null || fail "$tool missing; run just tools"
    done
    browser="$HOME/.local/bin/ab"
    if [[ ! -x "$browser" ]]; then browser=$(command -v ab || true); fi
    [[ -n "$browser" && "$("$browser" --help 2>&1)" == *'ab <lane>'* ]] || fail "browser-lanes ab missing; install its launcher at ~/.local/bin/ab or on PATH"
    [[ -f node_modules/vite/bin/vite.js ]] || fail "dependencies missing; run pnpm --dir console install --frozen-lockfile from the repo root"
    artifact_dir=$(mktemp -d "${TMPDIR:-/tmp}/delegate-console-shot.XXXXXX")
    export AB_PRINCIPAL="console-shot-${artifact_dir##*/}"
    unset AB_AGENT
    server_pid=
    browser_started=
    cleanup() {
        if [[ -n "$server_pid" ]]; then
            kill "$server_pid" 2>/dev/null || true
            wait "$server_pid" 2>/dev/null || true
        fi
        if [[ -n "$browser_started" ]]; then "$browser" scratch --mode desktop close >/dev/null 2>&1 || true; fi
    }
    trap cleanup EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    port=$(python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()')
    url="http://127.0.0.1:$port/?fixture=$1"
    VITE_FIXTURES=1 node node_modules/vite/bin/vite.js --host 127.0.0.1 --port "$port" --strictPort >"$artifact_dir/vite.log" 2>&1 &
    server_pid=$!
    echo "Console: $url"
    ready=
    for ((attempt=0; attempt<100; attempt++)); do
        kill -0 "$server_pid" 2>/dev/null || fail "Vite exited; see $artifact_dir/vite.log"
        if curl --noproxy '*' --fail --silent --max-time 1 "$url" >/dev/null; then ready=1; break; fi
        sleep 0.2
    done
    [[ -n "$ready" ]] || fail "Vite readiness timed out; see $artifact_dir/vite.log"
    browser_started=1
    "$browser" scratch --mode desktop open "$url"
    "$browser" scratch --mode desktop wait '[aria-label="Current workers"]'
    "$browser" scratch --mode desktop screenshot "$artifact_dir/$1.png" --full
    echo "Screenshot: $artifact_dir/$1.png"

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
