#!/bin/sh
set -eu

root=$(CDPATH='' cd -P "$(dirname "$0")" && pwd)
if ! command -v uv >/dev/null 2>&1; then
    echo "delegate: uv is required; install uv and git, then reconnect the delegate server." >&2
    exit 127
fi

# Include the lock's checksum and byte count; a missing lock must fail before uv starts.
lock=$(cksum <"$root/uv.lock")
hash=$(printf '%s\n%s\n' "$root" "$lock" | cksum)
hash=${hash%% *}
export PYTHONDONTWRITEBYTECODE=1
export UV_PROJECT_ENVIRONMENT="${XDG_CACHE_HOME:-$HOME/.cache}/iorlas-delegate/envs/$hash"
export PYTHONPATH="$root/src${PYTHONPATH+:$PYTHONPATH}"
if [ "$#" -gt 0 ]; then
    set -- -m delegate "$@"
else
    set -- "$root/src/delegate/server.py"
fi
exec uv run --project "$root" --locked --no-dev --python 3.12 python -B "$@"
