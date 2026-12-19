#!/usr/bin/env bats

setup() {
    bats_require_minimum_version 1.14.0
    project="$BATS_TEST_TMPDIR/plugin with spaces"
    mkdir -p "$project"
    project=$(cd "$project" && pwd -P)
    cp -f "$BATS_TEST_DIRNAME/../../launch.sh" "$project/launch.sh"
    printf 'locked dependencies\n' > "$project/uv.lock"
    export LAUNCH_CAPTURE="$BATS_TEST_TMPDIR/uv-call"
    export XDG_CACHE_HOME="$BATS_TEST_TMPDIR/cache with spaces"
    launcher_path="$BATS_TEST_DIRNAME/stubs"
}

@test "missing uv fails with installation guidance" {
    mkdir -p "$BATS_TEST_TMPDIR/no-uv"
    cp -f "$launcher_path/dirname" "$BATS_TEST_TMPDIR/no-uv/dirname"
    run -127 env PATH="$BATS_TEST_TMPDIR/no-uv" /bin/sh "$project/launch.sh"
    [ "$status" -eq 127 ]
    [[ "$output" == *'uv is required'* ]]
    [ ! -e "$LAUNCH_CAPTURE" ]
}

@test "missing lock fails before uv runs" {
    rm -f "$project/uv.lock"
    run env PATH="$launcher_path" /bin/sh "$project/launch.sh"
    [ "$status" -ne 0 ]
    [ ! -e "$LAUNCH_CAPTURE" ]
}

@test "exec uses the locked runtime and preserves exit status" {
    run env PATH="$launcher_path" UV_STUB_STATUS=23 /bin/sh "$project/launch.sh"
    [ "$status" -eq 23 ]
    [[ "$output" == *$'arg:run\narg:--project\narg:'"$project"*$'arg:--locked\narg:--no-dev\narg:--python\narg:3.12\narg:python\narg:-B\narg:'"$project/src/delegate/server.py" ]]
    [[ "$output" == *'bytecode:1'* ]]
}

@test "CLI arguments dispatch from an installed path with spaces" {
    run env PATH="$launcher_path" /bin/sh "$project/launch.sh" feed snapshot
    [ "$status" -eq 0 ]
    [[ "$output" == *$'arg:python\narg:-B\narg:-m\narg:delegate\narg:feed\narg:snapshot' ]]
}

@test "cache key is stable and changes with lock contents or install path" {
    run env PATH="$launcher_path" /bin/sh "$project/launch.sh"
    [ "$status" -eq 0 ]
    IFS= read -r first < "$LAUNCH_CAPTURE"
    [[ "$first" == "$XDG_CACHE_HOME/iorlas-delegate/envs/"* ]]

    run env PATH="$launcher_path" /bin/sh "$project/launch.sh"
    [ "$status" -eq 0 ]
    IFS= read -r same < "$LAUNCH_CAPTURE"
    [ "$first" = "$same" ]

    printf 'changed dependency lock\n' > "$project/uv.lock"
    run env PATH="$launcher_path" /bin/sh "$project/launch.sh"
    [ "$status" -eq 0 ]
    IFS= read -r changed < "$LAUNCH_CAPTURE"
    [ "$first" != "$changed" ]

    other="$BATS_TEST_TMPDIR/other plugin"
    mkdir -p "$other"
    cp -f "$project/launch.sh" "$project/uv.lock" "$other/"
    run env PATH="$launcher_path" /bin/sh "$other/launch.sh"
    [ "$status" -eq 0 ]
    IFS= read -r moved < "$LAUNCH_CAPTURE"
    [ "$changed" != "$moved" ]
}
