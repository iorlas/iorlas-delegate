# Verification receipts: slice 1b

Delegate runs one locally approved repository gate after the final successful build attempt. Execution state and the worker's
answer remain separate from verification: `done` means the worker finished, not that its changes passed. Receipts never grant
permission to commit, merge or release. Missing declarations, approvals or prerequisites do not block delegation.

The supervisor freezes the brief digest, assignment lineage, canonical repository identity, base commit/tree, clean status and
committed declaration before the first attempt. Fallback shares that baseline. Dirty bases are allowed and explicitly recorded;
changed paths are measured against the committed base, including pre-existing edits. Scout/think never run verification.

Candidate capture uses NUL-delimited Git paths, a private disposable object store and index under `/tmp`, exact bytes and modes,
and a second complete content scan. The owner's index, objects and refs are read only. Temporary copies and objects are deleted
after capture. Unsupported links, credential paths, filters, sparse entries, submodules, unresolved entries, unreadable content
and bounds prevent verification. Limits are 20,000 files and 128 MiB; completed captures record bytes and elapsed time.

## Declaration and approval

The declaration is `<base>:.config/delegate/verify.json`, read from the committed blob, never from the worker's edited file:

```json
{"v":1,"gate":["python3","gate.py"],"editable":["src/"],"timeout_s":900,"acceptance":"gate"}
```

`gate` is a nonempty argv, not a shell string. `editable` contains exact relative paths or directory prefixes ending in `/`.
`timeout_s` defaults to 900 and must be an integer from 1 through 3600. `acceptance` defaults to `review`.
The machine-local `app_dirs.config_dir("delegate") / "verification.json"` has this shape:

```json
{"<repository identity>":{"<declaration SHA-256>":"gate"}}
```

Repository identity is SHA-256 of filesystem-encoded canonical root, NUL, canonical worktree Git directory. Declaration digest
is SHA-256 of the committed blob bytes. Local approval is `review` or `gate`; gate approval also requires repository acceptance
`gate`. Local review approval may narrow gate acceptance. Nothing in a brief or worker output supplies approval. Reapproval is
needed when the repository identity or declaration changes. Set `XDG_CONFIG_HOME` to isolate this file below `delegate/`, and
`DELEGATE_DATA_DIR` to isolate session storage without copying credentials or modifying the user's registry.

## Gate execution and disposition

Scope violations reject without running the gate: changes outside `editable`, declaration/configuration, tests/fixtures,
recipe/lock files, scripts/tools, and existing repository files named directly in gate argv are protected. The policy lives in
`verification.protected`; an allowlist cannot override these protections. This conservative check includes deletes and modes.

The supervisor uses pinned `stream_proc.run_registered`: detached child, durable identity registration before argv execution,
null stdin, merged byte-exact stdout/stderr, bounded wall time, cooperative stop and tree cleanup. It runs in the actual repository
root using the same scrubbed environment as workers, including linked-worktree mise trust. Coordinator secret and launcher
variables are removed by `child_env.scrub`; inherited PATH and ordinary user tools/caches remain available. No dependencies or
shelf APIs were added. Codex build retains workspace-write with network disabled; scout/think retain read-only on launch,
fallback and resume. This worker sandbox does not isolate the verifier.

`verify.log` is created exclusively with mode 0600, retaining at most 1 MiB. The check records SHA-256 of the complete combined
stream, truncation/completeness flags, start time, elapsed milliseconds, exit code and signal. Candidate identity is captured
before and after the gate. A changed candidate makes the receipt unverified even if the check passed. Stop requests cancel the
registered tree, preserve the worker answer, and prevent acceptance, including requests racing with result publication.

- Exit zero with local `gate` approval: `accepted`, check outcome `passed`.
- Exit zero with local `review` approval: `unverified` with `gate passed, review required`, check outcome `passed`.
- Other nonzero exit: `rejected`, with gate name and exit code. Exit 127 or execution failure: `unverified · gate could not start`.
- Timeout, signal, cancellation, uncertain custody or incomplete capture: `unverified` with the corresponding reason.
- A later candidate/base/approval change: `superseded`. No unknown or nonzero result establishes acceptance.

The four dispositions remain accepted/rejected/unverified/superseded. `passed` is a check outcome, not a fifth disposition.

## Surfaces and limits

`wait` prints the verdict on its second outcome line, for example `✓ accepted · python3 gate.py · exit 0 · tree 91ac630e · 1 files`.
`sessions` adds `accepted@91ac630e` (or the other disposition). Explicit inspection and wait rehash current content; historical
list rows do not scan checkouts or rewrite `result.json`. Console JSON exposes `verification` and `verification_text` through
existing Info Raw fields. The finished header badge is deferred because the console source and bundle caps are full; no budgets
were raised or unrelated UI removed. The four MCP schemas/descriptions and token budget are unchanged.

Every receipt states `isolation: "none"` and `verifier: "same-user supervisor child"`. This is mechanical evidence from a
same-user process, **not tamper-proof custody**. A malicious writer can attack user tools, indirect gate dependencies, processes,
configuration and receipt storage. The supervisor hashes before and after, not continuously; an edit restored between scans can
escape detection. The gate executes the real checkout, not the copied snapshot. Generated tracked/untracked content can change
the candidate and invalidate a passing gate. No offline toolchain pinning, sandbox-exec isolation, separate verifier identity,
gate-runner snapshot API or structured assertion-count contract is claimed. Those remain for stronger execution/custody work;
independent adversarial probes and review remain slices 2–3 (`probes` and `review` are null).

Hermetic controls use fake agents and real small gate scripts in disposable Git repositories. Tree-only fixture baselines reuse
an existing immutable commit without creating commits/branches; committed-blob lookup is tested separately. Controls cover lying
answers and fabricated receipts, failing code, gate/test edits and deletion, review/gate approval, same-size supersession,
concurrent capture/gate edits, timeouts, detached descendant cleanup, cancellation preserving the answer, signals/127 and bounded
private logs with full-stream digests. An additional hermetic soak completed 20 consecutive accepted fake-agent builds with
distinct trees and a 65-second gate that remained running/verifying at 61 seconds before acceptance. These are mechanical
controls, not live-model evidence. Real MCP Haiku builds used committed declarations in authorized disposable `/tmp` repos,
with repository-local fixture author settings and isolated `XDG_CONFIG_HOME`/`DELEGATE_DATA_DIR`. A source edit was accepted
(exit 0, one check); an instructed code-breaking edit was rejected (exit 1, one check); editing the protected gate file was
rejected for scope violation (zero checks, no verifier log). The earlier no-declaration build was unverified (zero checks).
Full receipts, MCP replies and verbatim wait outputs are retained in `.cache/verification-live-four.json`. Cleanup of the five
owned fixture roots was attempted, but the execution hook rejected `rm -rf`; no alternative deletion method was attempted.
Their exact remaining paths and the denial are recorded in `.cache/verification-fixture-cleanup.json`.
