# Phase 1 blueprint audit and plan

Audit date: 2026-12-12. Repo HEAD and origin/main: `db6063f3f9718c0eb0357305bc80d3ac14df2bd0`; plugin version 0.78.0. Shelf HEAD and origin/main: `8780a9dde40dfa2817f3012c31ba71beae070099`; blueprint 0.43.5; checkpoint set `6524c4bf0094`. No remote refresh was requested; refs are local observations.

This is the requested evidence ledger, not a replacement task tracker. Beads task: `delegate-g8z0`. No remediation. Only blueprint.toml fact classifications and this ledger are new non-ignored files. Reports under .config/blueprint/reports ignore themselves. No commits, branches, worktrees, merges, resets, stashes, tags, pushes or bd hook installation were performed by this agent. The engine initialized disposable repositories for its ignore checks and cloned HEAD for clean-clone; the snapshot-commit path was not entered. No credentials were read and no sandbox denial occurred.

## Commands and scope

1. Read gate_clone.py first, then README.md, constitution, integrations and AGENTS.md; blueprint SKILL sections 1–2 and beads workflow. Ran bd prime/ready and created/claimed the audit task.
2. Ran `PYTHONPATH=~/Workspaces/shelf/packages/blueprint/src python3 -m blueprint check --repo . --audit --write` (exit 1); read generated report README.
3. Ran `... plan --repo . --audit` (exit 0), then `... plan --repo . --audit --json` for complete untruncated remediation text, before creating tracked-scope documents. Ran `... check --list --json` for exact checkpoint statements. All three full audit invocations started with an empty git status.
4. Classified facts afterward. Verified TOML/profile detection without executing checkpoints again; a full audit on the now-dirty tree could create a prohibited temporary snapshot commit. No just check-all or remediation/install commands ran.

## Can gate.clean-clone touch this checkout's Git state?

No direct source-Git mutation is present in this implementation: source commands are rev-parse, status and ls-files; clone checkout/setup/gate and snapshot init/add/commit run with temporary cwd. `Context.run_fresh` strips GIT location variables (model.py:398–411); clone disables checkout hooks (gate_clone.py:178–190), and `_clone_env` strips BD_*/BEADS_* routing variables (128–136). Git clone may hard-link local objects, but refs/index/config are separate.

It is not a universally mutation-free audit: it runs mise trust/install, uv sync, bd bootstrap and arbitrary repo gate recipes; on failed HEAD plus dirty source, `_snapshot` commits copied files in a temporary repo (194–208,234–252). Its snapshot copy follows regular-file symlinks, another reason not to treat it as a secret-safe generic sandbox. This repo's current just check resolves only lint/types/rules, not check-all. In this run setup failed at mise install before uv sync, bd bootstrap or just check. Source Git remained clean through the audit/plan invocations, and core.hooksPath stayed the existing shared beads path. Do not repeat a full audit under current no-commits instructions once docs are dirty.

## Summary as printed by check --audit

| layer | concern | ✅ | ❌ | ⚠️ | 🔒 | first to fix |
|---|---|---|---|---|---|---|
| Generic: any repo | secrets | 0 | 1 | 0 | 0 | `secrets.scanner`: no gitleaks pin in mise.toml (ADR 0024: every tool the repo runs is pinned) |
|  | hooks | 0 | 0 | 0 | 0 | - |
|  | gate | 11 | 7 | 2 | 0 | `gate.hooks-recipe`: no hook config (.config/pre-commit-config.yaml); unmerged remote branch(es) hold gate… |
|  | backlog | 9 | 5 | 0 | 0 | `backlog.strict-config`: no-git-ops unset (want true); create.require-description=false (want true)… |
|  | workflows | 0 | 0 | 0 | 0 | - |
|  | tools | 3 | 0 | 0 | 0 | - |
| Stack-specific | stack/python-uv | 4 | 14 | 0 | 0 | `stack.python-uv.cli-help-tested`: no test runs src/delegate/__main__.py with --help (only tracked test files are read… |
|  | stack/node | 1 | 0 | 11 | 0 | `stack.node.toolchain`: unproven-standard: a declared Node range (`engines.node`) and package manager… |
|  | stack/shell | 2 | 0 | 4 | 0 | `stack.shell.formatter`: unproven-standard: shfmt 3.14.1 (mvdan/sh; mise `shfmt`) with `-d`, its style in a… |
|  | stack | 6 | 5 | 1 | 0 | `stack.edges`: python-uv and node share the repo and no [[edge]] says how they touch |
|  | layout | 4 | 0 | 2 | 0 | `layout.stacks-in-own-folders`: 2 code bases (python-uv, node) and python-uv at the repo root, not backend/; node in… |
| Framework-specific | framework/vite | 1 | 0 | 3 | 6 | `framework.vite.project-hygiene`: unproven-standard: .npmrc with engine-strict=true in the Vite folder, so a Node or pnpm… |
| Agent harness | agents | 1 | 4 | 1 | 0 | `agents.bd-metrics-off`: BD_DISABLE_METRICS is not "1" in .claude/settings.json env |

These are the original engine verdicts before writing fact classifications, not claimed post-remediation results. The six locked Vite rows are blueprint gaps; zero-count hooks/workflows rows are not passes.

## Stack and surface fit

| item | judgment | evidence |
|---|---|---|
| python-uv | Evidenced profile fits backend at repository root | pyproject.toml, uv.lock, src/delegate; Python 3.12+ and uv |
| node | Provisional application profile fits console; node-tooling does not | React/TypeScript, Vitest, console/tsconfig.json |
| frameworks/vite | Provisional framework profile fits console | console/vite.config.ts and package.json |
| shell | Provisional profile fits launch.sh logic | cache key, dependency checks and uv launch |
| mcp-server | Surface fits; frameworks/mcp does not | Custom stdio protocol; available framework prescribes FastMCP/verbs |
| http-server / web-ui / cli | Surfaces fit | web.py, console, __main__.py |
| stores-data / llm-backed | Traits fit | local registry, model harness routing |
| plugin distribution / framework-neutral JSON API | No standard for this stack yet | launch.sh, plugin manifest, docs/dev/console-api.md |

Accepted seven fact classifications with decided_by=agent. Detector initially emitted no facts/evidence; no detected evidence required rejection. Left deployed, ships-image, holds-secrets and scheduled-jobs unanswered for owner scope; see Q25–Q28. No module/edge declarations, profile adoptions, waivers or overrides were applied.

## Plan grouped by engine fixer

Engine auto/agent labels do not override coordinator restrictions. All recipes below are proposals only. Hook/config/sync/Git operations require a coordinator-owned later phase; no generic yes is requested here.

### auto (10)

| checkpoint | evidence | proposed engine remediation |
|---|---|---|
| `backlog.hooks-installed` | bd injected its block into post-checkout, post-merge, pre-commit, pre-push, prepare-commit-msg | bd hooks uninstall; prek install -c .config/pre-commit-config.yaml |
| `backlog.hooks-recipe` | no hook config (.config/pre-commit-config.yaml) | `uv run blueprint init` writes the recipe (gate.hooks-recipe asks for it too) |
| `gate.hooks-installed` | core.hooksPath is /Users/iorlas/Workspaces/iorlas-delegate/.beads/hooks: a fresh clone runs no hooks, and prek refuses to install | git config --unset core.hooksPath; prek install -c .config/pre-commit-config.yaml |
| `gate.just-fmt` | `just --fmt --check` fails on justfile | just --fmt --justfile justfile |
| `gate.just-minimum-version` | no `set minimum-version`: an older just fails on modules, `[script]` or `[arg]` with a parse error that names no version | add `set minimum-version := '1.58.0'` to the justfile (`blueprint gate render` writes it into base.just) |
| `stack.python-uv.python-pin` | no .python-version | uv python pin 3.12 (X.Y or X.Y.Z, the version you run); commit it |
| `stack.python-uv.uv-version` | no [tool.uv] required-version | add [tool.uv] required-version = ">=<the uv you run>" |
| `agents.bd-metrics-off` | BD_DISABLE_METRICS is not "1" in .claude/settings.json env | add "env": {"BD_DISABLE_METRICS": "1"} |
| `agents.session-hooks` | missing a Stop hook listing beads left in_progress, so no session ends with work silently open | copy both hooks from the shelf's .claude/settings.json |
| `agents.worktrees` | not ignored by a .gitignore in the repo (.git/info/exclude and the global excludes do not count): .claude/worktrees/ | printf '.claude/worktrees/\n' >> .gitignore |

### agent (26)

| checkpoint | evidence | proposed engine remediation |
|---|---|---|
| `backlog.lint` | 25 beads miss sections: Acceptance Criteria x25, Steps to Reproduce x1; first: delegate-s1qs, delegate-sbxq, delegate-8pf0, delegate-xen9, delegate-h5km | add the missing sections (acceptance criteria, description) to each bead named |
| `backlog.no-duplicate-remote` | sync.remote git+https://github.com/iorlas/iorlas-delegate.git repeats git origin https://github.com/iorlas/iorlas-delegate.git | delete the `sync:` block from .beads/config.yaml: bd takes the Dolt remote from git origin, so the clone's own transport always works; a copy goes wrong the day one machine uses ssh and another https |
| `backlog.strict-config` | no-git-ops unset (want true); create.require-description=false (want true); validation.on-create=none (want error); validation.on-close=none (want error); validation.metadata.mode=none (want error); export.auto comes from default, not .beads/config.yaml; export.git-add comes from default, not .beads/config.yaml; import.auto=true (want false); dolt.auto-push unset (want true) | edit .beads/config.yaml directly (a dotted key is nested YAML, `import.auto` is `import:` then `  auto: false`): no-git-ops: true; create.require-description: true; validation.on-create: error; validation.on-close: error; validation.metadata.mode: error; export.auto: false; export.git-add: false; import.auto: false; dolt.auto-push: true; not `bd config set`, which writes bd's database; unset any BD_*/BEADS_* override, then confirm `bd config show --json` lists each with "source": "config.yaml"; in a git worktree bd reads the main checkout's .beads/config.yaml (`bd where`): the row passes once this branch merges |
| `gate.clean-clone` | fresh-clone step `mise install --locked` failed: mise ERROR Run with --verbose or MISE_VERBOSE=1 for more information | run `mise trust --yes && mise install --locked` in the clone: until the config is trusted every mise shim (uv, bd) refuses |
| `gate.just-quoting` | a parameter outside quotes splits on spaces and expands globs: pin: {{ tool }} | write `'{{ param }}'` or `{{ quote(param) }}`, or constrain it with `[arg('param', pattern='[A-Za-z0-9_.-]+')]` (a variadic `+names` is a list and stays bare) |
| `gate.just-script` | lint is a shell shebang recipe: `[script]` under the script-interpreter setting does the same; types is a shell shebang recipe: `[script]` under the script-interpreter setting does the same | mark the recipe a bare `[script]` and drop its shebang and `set -euo pipefail`; declare `set script-interpreter := ['bash', '-euo', 'pipefail']` once (`blueprint gate render` writes it into base.just) |
| `gate.module-declared` | console holds code but no [[module]] declares it | add to .config/blueprint.toml: [[module]] path = "console" stack = "node"  |
| `secrets.scanner` | no gitleaks pin in mise.toml (ADR 0024: every tool the repo runs is pinned) | add `gitleaks = "<version>"` under [tools] in mise.toml, then `mise lock` |
| `stack.edges` | python-uv and node share the repo and no [[edge]] says how they touch | declare each contact in .config/blueprint.toml: [[edge]] from = <stack>, to = <stack>, via = <contract file>, reason = <why>; an undeclared cross-stack path selects every test |
| `stack.mise-no-ranges` | 1 tool(s) not pinned exactly: mise.toml: pipx:import-linter = '2.15'. Why it matters: mise looks `latest` up over the network; for an `npm:` tool that is `npm view`, and when `npm` is a mise shim the lookup re-enters mise and starts again: on pix ~4,240 `npm view` processes at ~40 MB each ran the host out of memory (2026-12-04) | pin each to an exact x.y.z (`mise latest <tool>` prints the current one), then `mise lock` and commit; a file installed outside the repo (an image's `/etc/mise/config.toml`) is judged here too |
| `stack.python-uv.pyrefly-errors` | pyrefly error kinds not set to `error`: unused-coroutine, explicit-any, no-any-return-explicit, no-any-return-implicit, unused-ignore, unused-type-ignore | add to [tool.pyrefly.errors] (or [errors] in pyrefly.toml): unused-coroutine = "error" explicit-any = "error" no-any-return-explicit = "error" no-any-return-implicit = "error" unused-ignore = "error" unused-type-ignore = "error"  |
| `stack.python-uv.ruff-rules-kept` | ruff rules no longer selected: A001, ASYNC | select them again in [tool.ruff.lint] select (their family, e.g. `B` for B023 and B006), or take them out of `ignore` |
| `stack.tool-pins` | rg is not pinned (the repo runs it: agent search and counts); ast-grep is not pinned (the repo runs it: agent bulk edits); bd is not pinned (the repo runs it: .beads/); import-linter '2.15' is not an exact version; no a recipe (`just tools`) that runs `MISE_IGNORED_CONFIG_PATHS="$HOME/.config/mise" MISE_SYSTEM_CONFIG_FILE=/nonexistent/mise/config.toml mise install --locked`: the user's own `latest` tools would make `--locked` fail | fix each pin in mise.toml, then `mise lock` and commit both (ADR 0024) |
| `stack.python-uv.cli-help-tested` | no test runs src/delegate/__main__.py with --help (only tracked test files are read: `git add` a new one) | add a scenario per console script and per directly run script: `<script> --help` exits 0, prints its usage and changes nothing (no server started, no file written); an unknown flag exits 2 (ADR 0025) |
| `stack.python-uv.coverage` | pytest-cov with a floor not set up (missing pyproject.toml or pyproject.toml with 'pytest-cov' or pyproject.toml with '[tool.coverage' or justfile with 'coverage run' or justfile with '--cov') | uv add --dev pytest-cov; run pytest with --cov-fail-under=65 (the default floor: low on purpose, a backstop; set it higher only when the owner asks) |
| `stack.python-uv.dep-audit` | blueprint's `dep-audit` step: pip-audit (a dev dependency, pinned by uv.lock) over the exported lock; a known vulnerability fails unless `.config/dep-audit/exceptions.toml` allows it with a reason and an `until` date, and an entry no longer needed fails too not set up (missing pyproject.toml with 'pip-audit') | `uv add --dev pip-audit`, then `uv run blueprint gate render` adds the `dep-audit` step (python -I -m blueprint.dep_audit); an exception is `[[exception]] package, version, ids, reason, until` in .config/dep-audit/exceptions.toml |
| `stack.python-uv.dependencies` | deptry (unused, missing, transitive) not set up: nothing in the repo configures it, and the gate never runs `deptry` | uv add --dev deptry |
| `stack.python-uv.formatter` | ruff format set up, but the gate never runs `ruff format --check`, or version-pinned Ruff through `uv tool run` or `uvx`, or ruff-pre-commit's `ruff-format` hook, run by the gate's `pre-commit run`, or blueprint's own `gate lint`, which runs `ruff format --check` over the repo's [tool.blueprint.gate] paths | run `ruff format --check` from `just check`, or version-pinned Ruff through `uv tool run` or `uvx`, or ruff-pre-commit's `ruff-format` hook, run by the gate's `pre-commit run`, or blueprint's own `gate lint`, which runs `ruff format --check` over the repo's [tool.blueprint.gate] paths |
| `stack.python-uv.hooks` | prek runs `blueprint gate hook` on the staged files: secret scan, guard, preset drift, ruff check and format --check not set up (missing .config/pre-commit-config.yaml with 'blueprint gate hook' or .config/pre-commit-config.yaml with 'ruff check'; .config/pre-commit-config.yaml with 'blueprint gate hook' or .config/pre-commit-config.yaml with 'ruff format') | add the blueprint-hook local hook (`uv run blueprint gate hook`) to .config/pre-commit-config.yaml after bd's entries |
| `stack.python-uv.linter` | ruff check, the shelf's rule set not set up (missing a ruff lint config that selects "S" or "ALL" and does not ignore it) | copy [tool.ruff.lint] from the shelf (`blueprint init` writes it); it selects `S` (security) and `C90` (complexity), or `ALL` |
| `stack.python-uv.spelling` | codespell not set up (missing pyproject.toml with '[tool.codespell]') | uv add --dev codespell; copy [tool.codespell] from the shelf |
| `stack.python-uv.stdlib-shadow` | blueprint's `stdlib-shadow` step: no tracked `*.py` file or package folder is named like a standard library module where a script run puts it first on sys.path (`scripts/queue.py` broke 729 jobs: `module 'queue' has no attribute 'SimpleQueue'`); the repo's reasoned exceptions, each with an optional `until`, are `.config/stdlib-shadow/allow.toml` not set up: nothing in the repo configures it, and the gate never runs `blueprint.stdlib_shadow` | `uv run blueprint gate render` adds the `stdlib-shadow` step (python -I -m blueprint.stdlib_shadow); rename the file, or allow it in .config/stdlib-shadow/allow.toml with a reason |
| `stack.python-uv.tests` | pytest, strict markers not set up (missing pyproject.toml with '[tool.pytest.ini_options]'; pyproject.toml with 'pytest-timeout'; pyproject.toml with 'timeout ='; pyproject.toml with 'strict-markers'; pyproject.toml with 'filterwarnings') | uv add --dev pytest pytest-xdist pytest-timeout; set `timeout = 900` (seconds, generous) in [tool.pytest.ini_options]: with no CI a hung test otherwise hangs the gate; `--strict-markers` in `addopts`; `filterwarnings = ["error", ...]` (list a third party's own warning as a scoped ignore, never drop the error) so a typo in a marker fails instead of silently selecting nothing |
| `stack.python-uv.toolchain` | uv, with a committed lockfile and a declared Python range set up, but the gate never runs `uv lock --check` | run `uv lock --check` from `just check` |
| `stack.python-uv.types` | pyrefly, strict preset not set up (missing pyproject.toml with 'preset = "strict"' or pyrefly.toml with 'preset = "strict"') | uv add --dev pyrefly; copy [tool.pyrefly] from the shelf (`blueprint init` writes it) |
| `agents.instructions` | AGENTS.md holds all project instructions; CLAUDE.md imports it with `@AGENTS.md` | Coordinator selected the import pointer on 2026-12-13 so Claude loads the same instructions without duplication; see the follow-up below. |

### owner (24): numbered questions grouped by decision area

Each row is a separate pending question: approve its recommended answer? Recommendations are not recorded owner decisions. Checkpoint statements below are exact `check --list` text.

#### Gate, layout and exclusions

| question | checkpoint | checkpoint statement | recommended answer | audit evidence |
|---|---|---|---|---|
| Q1 | `gate.hooks-recipe` | prek owns the git hooks through .pre-commit-config.yaml and pre-push runs the gate | Have the coordinator compare origin/claude/dg-dxl and origin/release/A1 and choose the gate source before creating or installing prek hooks. | no hook config (.config/pre-commit-config.yaml); unmerged remote branch(es) hold gate files: origin/claude/dg-dxl changes justfile; origin/release/A1 changes justfile |
| Q2 | `gate.runs-blueprint` | `just check` runs blueprint's per-commit checkpoints (`just blueprint`) | After choosing the gate source, add the pinned blueprint per-commit check to just check; preserve a measured fast gate. | `just check` never runs blueprint; unmerged remote branch(es) hold gate files: origin/claude/dg-dxl changes justfile; origin/release/A1 changes justfile |
| Q3 | `layout.root-files-in-config` | tool config files sit in .config/ and caches in .cache/, not at the repo root (ADR 0035) | Approve moving the mise config and lock together into .config/ with every caller updated by the coordinator. | mise.toml at the root, mise.lock at the root |
| Q4 | `layout.stacks-in-own-folders` | with two code bases the root holds repo-level files only: each lives in backend/ or frontend/ (ADR 0034) | Approve the backend/frontend target layout in a later coordinated change, after checking launch.sh, packaging, static paths and tests; do not move files during onboarding phase 1. | 2 code bases (python-uv, node) and python-uv at the repo root, not backend/; node in console/, not frontend/ |
| Q5 | `stack.hidden-files` | every ignore, exclude and skip-header that hides files from the lint and type gates has a written reason | Review each exclusion, retain only justified workspace/cache/fixture exclusions with written reasons, and include Vite/Vitest config files in TypeScript checking. | .worktrees: ruff exclude; write its reason in .config/hidden-files/allow.toml, or remove the ignore; .slots: ruff exclude; write its reason in .config/hidden-files/allow.toml, or remove the ignore; .task: ruff exclude; write its reason in .config/hidden-files/allow.toml, or remove the ignore; tests/fixtures: ruff exclude; write its reason in .config/hidden-files/allow.toml, or remove the ignore; **/__pycache__/**: pyrefly project-excludes; write its reason in .config/hidden-files/allow.toml, or remove the ignore; tests/fixtures/**: pyrefly project-excludes; write its reason in .config/hidden-files/allow.toml, or remove the ignore |

#### Console Node profile

| question | checkpoint | checkpoint statement | recommended answer | audit evidence |
|---|---|---|---|---|
| Q6 | `stack.node.architecture` | node architecture: the profile's tool is set up and run by `just check` | Adopt dependency-cruiser with rules grounded in the console boundaries and a failing forbidden-edge example. | unproven-standard: dependency-cruiser: forbidden-edge rules between folders and workspace packages, no circular dependencies, one .dependency-cruiser.cjs not set up (missing console/.dependency-cruiser.cjs or console/.dependency-cruiser.js or console/.dependency-cruiser.mjs) |
| Q7 | `stack.node.coverage` | node coverage: the profile's tool is set up and run by `just check` | Measure coverage first, then adopt explicit Vitest line/branch floors that fail the gate. | unproven-standard: vitest coverage with thresholds that fail the run (any runner whose gate enforces a floor) not set up (missing console/package.json with 'coverage' or console/vitest.config.* with 'coverage') |
| Q8 | `stack.node.dep-audit` | node dep-audit: the profile's tool is set up and run by `just check` | Add the Node lock audit to the selected gate and report offline results without claiming a clean vulnerability scan. | unproven-standard: blueprint's `dep-audit` step: `pnpm audit --json` over the lockfile (no install); an advisory at or above the floor (`level` in `.config/dep-audit/node.toml`, default moderate) fails unless that file allows it with a reason and an `until` date, and an entry no longer needed fails too; offline it says so and passes without recording the tree as green set up, but the gate never runs `blueprint.node_audit` |
| Q9 | `stack.node.dependencies` | node dependencies: the profile's tool is set up and run by `just check` | Adopt knip configured for the actual console entrypoints and Vite/Vitest configs. | unproven-standard: knip (unused and missing dependencies, unused exports); versions pinned by the lockfile not set up (missing console/knip.json or console/knip.jsonc or console/package.json with '"knip"') |
| Q10 | `stack.node.formatter` | node formatter: the profile's tool is set up and run by `just check` | Adopt one pinned Biome formatter for console source. | unproven-standard: Biome (format and lint in one binary, one config) not set up (missing console/biome.json or console/biome.jsonc) |
| Q11 | `stack.node.hooks` | node hooks: the profile's tool is set up and run by `just check` | After the gate-source decision, add the accepted frontend checks to coordinator-owned prek hooks. | unproven-standard: prek runs biome and typos on staged files (pre-commit); just check on pre-push not set up (missing .config/pre-commit-config.yaml with 'biome'; .config/pre-commit-config.yaml with 'typos' or .config/pre-commit-config.yaml with 'codespell' or .config/pre-commit-config.yaml with 'blueprint gate') |
| Q12 | `stack.node.linter` | node linter: the profile's tool is set up and run by `just check` | Adopt Biome lint rules with errors and TypeScript type checking; review actual findings before changing suppressions. | unproven-standard: Biome recommended rules raised to errors; type-aware rules through tsc, not a second linter not set up (missing console/biome.json with 'linter' or console/biome.jsonc with 'linter') |
| Q13 | `stack.node.spelling` | node spelling: the profile's tool is set up and run by `just check` | Use one spelling configuration covering backend and console sources, rather than adding a redundant second spelling tool. | unproven-standard: typos (crate-ci) or codespell with a committed config not set up (missing typos.toml or _typos.toml or .typos.toml or .codespellrc or pyproject.toml with '[tool.codespell]' or the Python folder's [tool.codespell] with spell-paths reaching the node files) |
| Q14 | `stack.node.tests` | node tests: the profile's tool is set up and run by `just check` | Run the existing headless Vitest suite from just check through the chosen frontend gate. | unproven-standard: vitest, headless, run once (not in watch mode): the gate reaches no test runner (accepted: \bvitest\b, \bblueprint\.node_test\b, \bjest\b, \bnode --test\b, \bpnpm(?: run)? test\b) |
| Q15 | `stack.node.toolchain` | node toolchain: the profile's tool is set up and run by `just check` | Declare a supported Node engines range and exact pnpm packageManager, retain pnpm-lock.yaml and frozen installs; select versions from validated compatibility. | unproven-standard: a declared Node range (`engines.node`) and package manager (`packageManager`), one lockfile committed, installed with the lockfile frozen not set up (missing console/package.json with '"engines"'; console/package.json with '"packageManager"') |
| Q16 | `stack.node.types` | node types: the profile's tool is set up and run by `just check` | Run tsc --noEmit in just check and enable noUncheckedIndexedAccess after resolving its findings. | unproven-standard: TypeScript `strict` with noUncheckedIndexedAccess, `tsc --noEmit` in the gate set up, but the gate never runs `tsc` |

#### Launcher shell profile

| question | checkpoint | checkpoint statement | recommended answer | audit evidence |
|---|---|---|---|---|
| Q17 | `stack.shell.formatter` | shell formatter: the profile's tool is set up and run by `just check` | Adopt pinned shfmt and committed style settings for launch.sh after reviewing its formatting diff. | unproven-standard: shfmt 3.14.1 (mvdan/sh; mise `shfmt`) with `-d`, its style in a committed .editorconfig ([*.sh] indent_style, indent_size, switch_case_indent) not set up (missing .editorconfig with '[*.sh'; mise.toml with 'shfmt') |
| Q18 | `stack.shell.hooks` | shell hooks: the profile's tool is set up and run by `just check` | After accepting shell tools and the gate source, configure shellcheck and shfmt checks through coordinator-owned prek hooks. | unproven-standard: prek per commit on staged *.sh: shellcheck and shfmt -d, the commands the gate runs not set up (missing .config/pre-commit-config.yaml with 'shellcheck') |
| Q19 | `stack.shell.linter` | shell linter: the profile's tool is set up and run by `just check` | Adopt pinned shellcheck for launch.sh; justify each suppression inline. | unproven-standard: shellcheck 0.11.0 (koalaman/shellcheck; mise `shellcheck`) at its default severity (style and up) on every tracked script; each disable is an inline `# shellcheck disable=SCnnnn` with a reason not set up (missing justfile with 'shellcheck' or .config/pre-commit-config.yaml with 'shellcheck') |
| Q20 | `stack.shell.tests` | shell tests: the profile's tool is set up and run by `just check` | Adopt isolated launcher tests with stubbed external tools; cover missing uv, lock failure, cache identity and argument forwarding without launching a real model. | unproven-standard: bats-core 1.14.0 (mise `bats`, aqua:bats-core/bats-core) on tests/shell/*.bats: one file per script with logic, every external binary (ssh, python3, curl) a stub on PATH from tests/shell/stubs/, plain `[ ]` / `[[ ]]` assertions (no bats-support or bats-assert: nothing to pin or vendor); a sourced helper is sourced in a child `bash -c` so its `exit` fails the case, not the run not set up (missing tests/shell/*.bats; mise.toml with 'bats') |

#### Vite artifact and hygiene

| question | checkpoint | checkpoint statement | recommended answer | audit evidence |
|---|---|---|---|---|
| Q21 | `framework.vite.build` | vite build: the profile's tool is set up and run by `just check` | Run the console build in just check and measure its effect on the fast gate. | unproven-standard: `vite build` runs inside just check, so a config or plugin that no longer builds fails the gate, not a deploy set up, but the gate never runs `vite build` |
| Q22 | `framework.vite.project-hygiene` | vite project-hygiene: the profile's tool is set up and run by `just check` | Adopt console/.npmrc engine-strict=true after agreeing Node and pnpm versions. | unproven-standard: .npmrc with engine-strict=true in the Vite folder, so a Node or pnpm outside package.json's engines range refuses to install not set up (missing console/.npmrc with 'engine-strict=true') |
| Q23 | `framework.vite.surface-integrity` | vite surface-integrity: the profile's tool is set up and run by `just check` | Rebuild into a temporary directory and compare against committed console/dist, including deleted files and the backend served path; do not rely solely on the --emptyOutDir token. | unproven-standard: a committed build cannot go stale: when build.outDir is a committed folder (ogy: ../src/ogy/web/static, served by the Python app), the gate rebuilds into a temp dir and diffs it against the committed folder. Judged by the gate running `vite build --emptyOutDir` (the flag a rebuild into another folder needs). A repo whose build folder is ignored, not committed, waives this row with an [[override]] set up, but the gate never runs `--emptyOutDir` |

#### Other session

| question | checkpoint | checkpoint statement | recommended answer | audit evidence |
|---|---|---|---|---|
| Q24 | `agents.other-worktrees` | every other session's worktree merges into main and takes main's changes within a day | Have the coordinator resolve audit/blueprint with its owning session; preserve unlanded work before any cleanup. | audit/blueprint: behind main since 1144h ago |

#### Undetectable intended scope (only Denis can confirm)

25. **deployed:** Is there a shared/remote deployed service beyond local plugin installation? Recommended: no; current documented runtime is one local user.
26. **ships-image:** Is a container image a supported deliverable? Recommended: no; documented deliverable is a plugin plus committed console build.
27. **holds-secrets:** Does Delegate itself own persistent credentials, rather than using separately authenticated harnesses? Recommended: no; keep credential ownership with those harnesses.
28. **scheduled-jobs:** Are recurring unattended jobs part of product scope? Recommended: no; detached finite workers and idle cleanup are not a job scheduler.

#### Missing-standard research

29. Commission shelf research for custom MCP/JSON API contracts, plugin bootstrap/distribution and Vite’s six uncovered roles? Recommended: yes; research only, without migrating runtime frameworks or accepting provisional profiles on Denis’s behalf.

## Issues found so far

Stale scratchpad findings were hints only. No previous remediation, probe counts, machine failure cause, issue status or owner approval was carried forward. Each issue below has evidence from this run.

| ID | class | finding | evidence | disposition / limit |
|---|---|---|---|---|
| I01 | engine-defect | Audit can create temporary Git commits and has no exclusion switch | gate_clone.py:166-208,234-252: failing HEAD plus any uncommitted file triggers _snapshot, which runs init/add/commit in a temporary directory. check --help has only concern filtering, not checkpoint exclusion. | The two requested commands and the JSON plan ran before docs edits, while git status was empty; mise setup failed before the gate, so no snapshot was entered. Do not rerun a full audit on this dirty checkout under the no-commits instruction. |
| I02 | engine-defect | Clean-clone failure loses its actionable cause | gate.clean-clone evidence is only: fresh-clone step `mise install --locked` failed: mise ERROR Run with --verbose or MISE_VERBOSE=1 for more information. _cause takes the last non-runner stderr line. | Record failure honestly; the real underlying cause is unavailable. Do not infer a sandbox denial or repeat the stale global-pin explanation. |
| I03 | harness | Clean-clone setup could not complete on this machine | Both requested audit/plan commands returned the mise failure quoted in I02; blueprint check exited 1. | No OS sandbox denial was reported. No recovery install or environment workaround was attempted. just check, uv sync and bd bootstrap in the clone were not reached. |
| I04 | repo-conflict | Hook recipes target shared coordinator-owned Git state | gate.hooks-installed: core.hooksPath=/Users/iorlas/Workspaces/iorlas-delegate/.beads/hooks; backlog.hooks-installed lists post-checkout, post-merge, pre-commit, pre-push, prepare-commit-msg. | No hook install/uninstall or Git config changes. Auto labels are engine output, not authorization. |
| I05 | engine-defect | Owner gate decisions are not propagated to dependent recipes | gate.hooks-recipe and gate.runs-blueprint are owner rows due origin/claude/dg-dxl and origin/release/A1; backlog.hooks-recipe stays auto and proposes init; other hook rows propose install/uninstall independently. | Require coordinator gate-source decision before any dependent hook remediation. |
| I06 | repo-conflict | Strict backlog configuration requests automatic pushes and reads the main checkout | backlog.strict-config wants dolt.auto-push=true and states worktree bd reads the main checkout config; backlog.no-duplicate-remote reports duplicated sync.remote. | No config edits, sync or push. No no-push exception silently granted; coordinator must resolve the standard conflict. |
| I07 | template-ergonomics | No standard for this plugin-distributed backend/frontend lifecycle | README.md installation/runtime; launch.sh: cache environment keyed by install path plus uv.lock, uv run --locked --no-dev; plugin.json: /bin/sh launch.sh; web.py:28 serves console/dist. Available profiles have no Claude-plugin lifecycle profile. | No standard for this stack yet. Recommend shelf research covering bootstrap, immutable shelf pins, runtime without Node, release artifact integrity and update/reconnect semantics. |
| I08 | template-ergonomics | MCP framework profile does not fit custom stdio JSON-RPC | profiles/frameworks/mcp.toml explicitly layers on standalone FastMCP and verbs; profile.py:430 detects a fastmcp dependency plus FastMCP call. server.py:253 handles MCP directly; pyproject has neither FastMCP nor verbs. | Classify mcp-server surface only. No standard for this custom MCP implementation or a framework-neutral JSON API contract yet; do not migrate frameworks as an audit fix. |
| I09 | template-ergonomics | Vite has six explicit roles with no standard | Initial check reports framework.vite.{framework-version,binary-assets,embedded-script-lint,tests,architecture,hooks} as not checked, blueprint gap. | Research in shelf; none counts as verified coverage. No consumer engine edits. |
| I10 | engine-defect | Plan omits unchecked blueprint gaps | plan.py groups filters r.verdict.is_bad; plan --audit has 10 auto,26 agent,24 owner but no six not-checked Vite gap rows visible in check. | Carry all six gaps explicitly in this handoff. |
| I11 | engine-defect | Node type setup does not establish stated strictness | node.toml:37 promises strict plus noUncheckedIndexedAccess; config predicate line39 only searches for the string strict. console/tsconfig.json has strict=true, lacks noUncheckedIndexedAccess; check reports types set_up=yes. | Types still fails gate wiring. Do not infer all strictness settings were checked. |
| I12 | template-ergonomics | Vite integrity predicate is weaker than the stated artifact invariant | Vite surface-integrity row judges whether the gate runs --emptyOutDir; justfile console-check rebuilds in place and compares Git state, but is only reached by release-check, not check. | Recommend a temporary build plus full artifact comparison. A flag occurrence alone cannot prove integrity. |
| I13 | template-ergonomics | Shell strict-mode check excludes a non-executable script intentionally launched by sh | git ls-files -s launch.sh:100644; plugin.json invokes /bin/sh launch.sh. Engine strict-mode evidence: 0 executable scripts. launch.sh itself has set -eu. | Current source is strict, but engine green is vacuous for the actual launcher path; add invocation-aware coverage in shelf. |
| I14 | engine-defect | Declaring detected stacks loses roots | profile.py:489-510 sets found={} when declared.stacks exists, then stack_roots=_stack_roots(found); Node falls back from console/ to root. | Reverified directly in a detect-only in-memory State probe. Keep stacks detected; no state workaround or engine change. |
| I15 | template-ergonomics | Two-component Python version is treated as a range | mise.toml pipx:import-linter=2.15 and mise.lock records version=2.15; stack.tool-pins and stack.mise-no-ranges demand x.y.z. | Potential backend-aware normalization gap, not proven install failure. No resolver/network probe or pin changes during phase 1. |
| I16 | repo-conflict | Generic layout remediation changes runtime and distribution paths | layout.stacks-in-own-folders requests backend/ and frontend/; launch.sh expects root uv.lock and src/delegate/server.py; web.py:28 expects console/dist via parents[2]. | Target shape fits backend/frontend, but any future move must update launcher, static assets, tests and distribution together. No move or override now. |
| I17 | repo-conflict | Documentation shelf tag is stale | docs/dev/integrations.md:32 says any-agent-v0.30.0; all seven pyproject.toml source entries say any-agent-v0.30.1. | Record as documentation drift; do not change integration docs in this phase. |
| I18 | agent-mistake | Guessed paths/globs and oversized reads produced failed or truncated output | Reads of blueprint/cli.py, concerns/gate.py, stacks/shell.py, stacks/pins.py and src/delegate/cli.py failed; zsh rejected unmatched commands* and detect* globs; combined reads were truncated. | Corrected with rg discovery and focused reads; reread integrations.md and the required procedure. No claim rests on absent paths or unseen truncated text. |
| I19 | template-ergonomics | Skill output and survey instructions exceed the explicitly requested phase | User limits edits to blueprint.toml fact classifications and issues.md and asks every owner row; SKILL section4 normally caps asks at3 and section6 asks for survey/relay. | User scope/format wins. No survey/proposal files or remediation written; this evidence ledger contains all owner questions. |
| I20 | repo-conflict | Backlog and instruction cleanup overlaps existing work | bd ready includes delegate-7pa (remove injected bd blocks), delegate-8l7 (agent docs), delegate-sb7 (gate/hook decisions), delegate-mva, delegate-sss and delegate-0md. | Reuse these implementation follow-ups; audit task delegate-g8z0 records this handoff. Do not apply generic agent-doc recipes blindly. |

## Handoff and remaining work

Audit task `delegate-g8z0` covers phase 1 only. Existing implementation tasks remain open: `delegate-mva` (Python), `delegate-sb7` (gate/hooks), `delegate-sss` (console/shell/layout), `delegate-0md` (backlog), plus `delegate-7pa` / `delegate-8l7` for instruction ownership. Shelf gaps are recorded here for coordinator filing/reuse; no shelf database was changed.

Validation: requested audit (exit 1 with findings), requested plan (exit 0), JSON plan (exit 0), checkpoint listing, TOML parsing, detect-only assertions, unchanged checkpoint selection, git diff --check and final changed-path check. No product tests were run: no implementation changed, and clean-clone did not reach its gate. No later green audit is claimed.


# Phase 2 remediation (2026-12-12)

Owner decisions in this session supersede phase 1 proposals. Gate source is main's own justfile; origin/release/A1 is landed per owner, origin/claude/dg-dxl import-linter layers work remains unlanded for Denis. No Git mutations, hook installation, Git config changes, credentials, or shared Beads configuration edits are authorized. Bead operations explicitly requested by the owner use the repo database; configuration and hooks remain untouched.

Initial requested `check --repo . --audit --write` exited 1 with unchanged verdict counts. Git status before and immediately after: only `?? docs/blueprint/`. No sandbox denial was emitted. Scope decisions recorded as owner-rejected claims, reason `no`; the engine's classified entries mean positive claims, so negative answers use profile.rejected. Stack roots remain detected.

Owner-approved backend/frontend deferral: expiring override 2027-02-01 (51 days); follow-up `delegate-628v`. Hidden-files review and other sessions' worktrees remain owner-pending; no exemption was invented.

Initial `/usr/bin/time -p just check`: 7.39s, exit 1 at `uv run --locked` after a concurrent Python dependency edit made the lock stale. This is a contaminated timing, not a clean before-pass measurement (agent-mistake: the timing should have preceded worker startup). Ruff/type checks passed in that invocation. Final timing will be reported independently.

Shelf gaps deduplicated after `bd search "blueprint lacks"`: shelf-an4o (plugin distribution lifecycle) and shelf-vv01 (stdlib-style MCP/JSON API contracts) updated with this repo's evidence and proposed checkpoints. Uncovered Vite roles tracked separately (ID below after create completes). No shelf code changed.


## Phase 2 final engine summary

Full `check --repo . --audit --write`: exit 1, 20.35 seconds. The command used the requested shelf source on PYTHONPATH with the locked Python interpreter so blueprint package metadata exists. A temporary Git command guard protected later audits from commits/staging and forbidden ref mutations; read-only worktree listing and scratch ignore-check initialization remained allowed. No checkpoint was waived or skipped. The earlier overly broad guard distorted one intermediate agents probe; that probe is superseded by this complete audit. Only the engine-green rows below are claimed green.

| layer | concern | ✅ | ❌ | ⚠️ | 🔒 | first to fix |
|---|---|---|---|---|---|---|
| Generic: any repo | secrets | 1 | 0 | 0 | 0 | - |
|  | hooks | 7 | 0 | 0 | 0 | - |
|  | gate | 18 | 2 | 0 | 0 | `gate.hooks-installed`: core.hooksPath is /Users/iorlas/Workspaces/iorlas-delegate/.beads/hooks: a fresh clone… |
|  | backlog | 9 | 5 | 0 | 0 | `backlog.strict-config`: no-git-ops unset (want true); create.require-description=false (want true)… |
|  | workflows | 0 | 0 | 0 | 0 | - |
|  | tools | 3 | 0 | 0 | 0 | - |
| Stack-specific | stack/python-uv | 17 | 1 | 0 | 0 | `stack.python-uv.linter`: ruff check, the shelf's rule set not set up (missing a ruff lint config that selects "S"… |
|  | stack/node | 12 | 0 | 0 | 0 | - |
|  | stack/shell | 6 | 0 | 0 | 0 | - |
|  | stack | 10 | 2 | 1 | 0 | `stack.hidden-files`: .worktrees: ruff exclude; write its reason in .config/hidden-files/allow.toml, or remove… |
|  | layout | 4 | 0 | 2 | 0 | `layout.root-files-in-config`: mise.toml at the root, mise.lock at the root |
| Framework-specific | framework/vite | 4 | 0 | 0 | 6 | blueprint gap |
| Agent harness | agents | 5 | 0 | 1 | 0 | `agents.other-worktrees`: audit/blueprint: behind main since 1146h ago |

Structural green is not execution proof: the engine marks Python types green from configuration and gate reachability, while actual `just types` still has one error. It marks Node linter green even though Biome prints 31 CSS specificity warnings. Hook rows prove the written recipe only; installation remains prohibited.

## Phase 2 validation and timing

| command / scope | result | evidence / practical limit |
|---|---|---|
| Initial requested full audit | exit 1 | Before/after Git status only `?? docs/blueprint/`; HEAD clone setup failed at mise install. |
| Initial timed `just check` | exit 1, 7.39s | Dependency edits raced the measurement and made uv.lock stale; not a valid clean before-pass baseline. |
| Final timed `just check` | exit 1, 0.89s | Stops at src/delegate/registry.py:27: `Record = dict[str, Any]`, explicit-any. No passing gate or performance improvement claimed. |
| Stabilized `just test` | 110 passed, 99.25s pytest / 100.60s command | Combined statement/branch coverage 91.45%, profile floor 65. Final two Ruff-family selections and identical-code dev-tag normalization followed this source test run. |
| Ruff check and format | pass | Existing code formatted; A001/ASYNC added after a green probe. No ignored-rule or per-file-ignore growth. |
| `just rules` | pass | Nine structural tests; import-linter reports zero contracts kept/broken. This does not claim dg-dxl's unlanded layers contract. |
| Lock freshness / tools | pass | `just lock`, `just tools` locked installation. mise.lock upgraded to format 5 with generated dependency graphs under .mise/locks. |
| Dependency/spelling/stdlib checks | pass | deptry, codespell, blueprint.stdlib_shadow and blueprint.dep_audit exited 0. |
| Console module gate | pass | Frozen install, Biome (warnings noted), knip, 37-module/119-edge dependency-cruiser, strict indexed-access tsc, 172 Vitest tests, dependency audit and temporary build diff. |
| Console coverage floors | pass | Measured/enforced statements 94.69, branches 87.75, functions 96.25, lines 96.51 percent; all production source files included. |
| Console dependency audit | pass | Zero vulnerabilities across 398 dependencies. |
| Console artifact integrity | pass | Build to a temporary directory with --emptyOutDir; full recursive comparison against regenerated committed-path console/dist, including file names/deletions. |
| Shell | pass | Four Bats cases: missing uv, missing lock before uv, argument/exit forwarding, path/lock cache invalidation; ShellCheck 0.11.0 and shfmt 3.14.1. |
| Final diff hygiene | pass | git diff --check; source baseline JSON and ratchet JSON unchanged. |

## Phase 2 unresolved issues and restrictions

| ID | class | evidence | disposition |
|---|---|---|---|
| P2-01 | repo-conflict | Real pyrefly now has one error: shared JSON Record alias is dict[str, Any], forbidden by newly adopted explicit-any error. | delegate-mva remains open; precise heterogeneous record schemas need a further refactor. Required rule stays enabled; no baseline growth or suppression. |
| P2-02 | repo-conflict | Ruff security probe reports dynamic subprocess S603/S607 and S101 test assertions; enabling the whole S family cannot pass without code/policy work. | Python linter row remains red; delegate-mva. No API substitution merely to evade lint, no new ignores. S310 loopback transport was actually narrowed and tested. |
| P2-03 | engine-defect | Exact published PEP 440 import-linter 2.15 is rejected by stack.tool-pins / stack.mise-no-ranges. 2.15.0 resolves to 2.15 but mise loses its uv graph and locked install fails. | Restored working exact 2.15; shelf-gjbm filed after search. No waiver. |
| P2-04 | repo-conflict | core.hooksPath/shared .beads hooks; five hook files tracked; strict config and duplicate sync.remote target coordinator state; bd lint reports 26 older issues lacking sections. | delegate-sb7 / delegate-0md remain open. No hook/config/index changes or unrelated backlog rewrites. All three new repo beads have required sections. |
| P2-05 | harness | Cleanup command `rm -rf .config/mise` rejected: `rm -f style commands are not permitted. Use a safer approach`. | Exact denial reported immediately. No alternate deletion method attempted. Stale generated .config/mise metadata remains for coordinator cleanup (delegate-2g1e); keep authoritative root mise.lock and .mise/locks together. |
| P2-06 | agent-mistake | Initial requested dirty-tree audit was run without a Git mutation guard; HEAD setup failed and engine's snapshot path became eligible. Source inspection shows that path attempts a temporary commit. Initial invocation was not command-traced, so no successful temporary commit can be established or ruled out. | Do not claim globally that no temporary commits occurred. Source refs were not deliberately mutated; later audits had a commit/staging guard. Never repeat the unguarded path under these restrictions. |
| P2-07 | agent-mistake | Before timing ran after workers started; an intermediate guard also blocked read-only worktree listing / scratch ignore initialization, and an initial relay ran before the survey existed. | Timing labeled contaminated; guard corrected and final full audit supersedes intermediate results; survey written before final relay. |
| P2-08 | template-ergonomics | Biome ci exits 0 with 31 CSS noDescendingSpecificity warnings; structural Node linter predicate does not prove severity. | delegate-2y3c open for cascade-preserving cleanup and stronger severity. No blanket suppression added. |
| P2-09 | template-ergonomics | No standard for plugin distribution lifecycle, custom stdlib MCP/JSON contracts and six uncovered Vite roles. | Existing shelf-an4o and shelf-vv01 updated; new separate shelf-5mw9. No runtime framework migration. |
| P2-10 | engine-defect | Concern names stack/node and stack/shell select zero rows without error; Python metadata probe also crashed when blueprint was absent from the invoking interpreter. | Used real concern stack/framework and a locked interpreter for final evidence; existing shelf-itit covers actionable concern selection. Zero-row probes were not counted as passes. |
| P2-11 | repo-conflict | gate.clean-clone still reports HEAD `mise install --locked` failed, without an actionable underlying cause. | Red remains; no committed remediation exists to validate. No hook install or sandbox workaround attempted. |

No new waivers. Owner-approved layout override expires 2027-02-01 (51 days from this run), with exactly the supplied reason and decided_by=owner. Rejected deployed/ships-image/holds-secrets/scheduled-jobs facts use reason `no` and decided_by=owner. A negative answer is represented by profile.rejected, since profile.classified asserts a positive claim.

## Owner-pending and deferred rows

- `stack.hidden-files`: owner review of exclusions remains pending; no allow-file reasons or exemptions were invented.
- `agents.other-worktrees`: audit/blueprint is behind main (engine: 1146h); it belongs to its owning coordinator/session. No merge, update or deletion applied.
- `layout.root-files-in-config`: owner supplied a conditional decision; because just check is not green, the pair stays at root and delegate-2g1e records the deferred move. This is not a renewed approval request.
- `layout.no-stale-twin`: caused by stale generated .config/mise copies after the cleanup denial. Coordinator cleanup is needed; no override applied.
- `layout.stacks-in-own-folders`: owner-approved deferral, override and delegate-628v; backend/frontend move itself is not performed.

Denis: origin/claude/dg-dxl's import-linter layers contract remains unlanded work. Main's existing Ruff/pyrefly/test_rules gate was retained and extended, without merging any branch.

## Bead handoff

Implementation follow-ups delegate-mva, delegate-sb7, delegate-sss and delegate-8l7 are open and unassigned with observed validation and remaining work recorded. delegate-0md remains the shared-configuration follow-up. New repo beads are delegate-628v (stack move), delegate-2g1e (mise move/denied cleanup), delegate-2y3c (CSS specificity). Shelf gaps: shelf-an4o and shelf-vv01 updated, shelf-5mw9 and shelf-gjbm created. None of the incomplete implementation tasks was closed. No Git or Dolt remote sync was requested or performed explicitly; no hook installer was run.

## Files changed in this phase

The list includes formatted source/tests, rebuilt console artifacts, new tool metadata and this handoff. `.config/mise/locks/**` is stale generated metadata awaiting the denied cleanup; `.mise/locks/**` is referenced by the authoritative mise.lock and must accompany it. Reports under .config/blueprint/reports remain ignored. No credential files were read.

```text
.claude/settings.json
.config/mise/locks/npm-biomejs-biome/2.6.11/aube-lock.yaml
.config/mise/locks/npm-biomejs-biome/2.6.11/package.json
.config/mise/locks/npm-dependency-cruiser/18.9.1/aube-lock.yaml
.config/mise/locks/npm-dependency-cruiser/18.9.1/package.json
.config/mise/locks/npm-knip/6.55.0/aube-lock.yaml
.config/mise/locks/npm-knip/6.55.0/package.json
.config/mise/locks/npm-typescript/7.0.2/aube-lock.yaml
.config/mise/locks/npm-typescript/7.0.2/package.json
.config/mise/locks/npm-vite/8.4.2/aube-lock.yaml
.config/mise/locks/npm-vite/8.4.2/package.json
.config/mise/locks/npm-vitest/5.1.2/aube-lock.yaml
.config/mise/locks/npm-vitest/5.1.2/package.json
.config/mise/locks/pipx-import-linter/2.15/pyproject.toml
.config/mise/locks/pipx-import-linter/2.15/uv.lock
.config/mise/locks/pipx-pyrefly/1.4.0/pyproject.toml
.config/mise/locks/pipx-pyrefly/1.4.0/uv.lock
.config/pre-commit-config.yaml
.editorconfig
.gitignore
.mise/locks/npm-biomejs-biome/2.6.11/aube-lock.yaml
.mise/locks/npm-biomejs-biome/2.6.11/package.json
.mise/locks/npm-dependency-cruiser/18.9.1/aube-lock.yaml
.mise/locks/npm-dependency-cruiser/18.9.1/package.json
.mise/locks/npm-knip/6.55.0/aube-lock.yaml
.mise/locks/npm-knip/6.55.0/package.json
.mise/locks/npm-typescript/7.0.2/aube-lock.yaml
.mise/locks/npm-typescript/7.0.2/package.json
.mise/locks/npm-vite/8.4.2/aube-lock.yaml
.mise/locks/npm-vite/8.4.2/package.json
.mise/locks/npm-vitest/5.1.2/aube-lock.yaml
.mise/locks/npm-vitest/5.1.2/package.json
.mise/locks/pipx-import-linter/2.15/pyproject.toml
.mise/locks/pipx-import-linter/2.15/uv.lock
.mise/locks/pipx-pyrefly/1.4.0/pyproject.toml
.mise/locks/pipx-pyrefly/1.4.0/uv.lock
.python-version
AGENTS.md
README.md
console/.dependency-cruiser.cjs
console/.gitignore
console/.npmrc
console/biome.json
console/dist/assets/idle-Cqo1oPhl.svg
console/dist/assets/idle-DY2U1O20.svg
console/dist/assets/index-CIMGOpuR.js
console/dist/assets/index-D5bDax-f.js
console/dist/assets/index-DRD1m1mV.css
console/dist/assets/index-ddsVpJV_.css
console/dist/index.html
console/knip.jsonc
console/mod.just
console/package.json
console/pnpm-lock.yaml
console/src/App.tsx
console/src/Ledger.tsx
console/src/RecordedOutput.tsx
console/src/SessionView.tsx
console/src/Spend.tsx
console/src/WatchView.tsx
console/src/accessibility.test.ts
console/src/api.test.ts
console/src/api.ts
console/src/app.test.tsx
console/src/components.test.tsx
console/src/components.tsx
console/src/fixtures.ts
console/src/geometry.test.ts
console/src/geometry.ts
console/src/humanize.test.ts
console/src/humanize.ts
console/src/icons.test.tsx
console/src/icons.tsx
console/src/idle.svg
console/src/main.tsx
console/src/model.ts
console/src/polish.test.ts
console/src/polish.ts
console/src/polling.test.tsx
console/src/polling.ts
console/src/spend.test.tsx
console/src/spendModel.ts
console/src/storage.ts
console/src/style.css
console/src/test-setup.ts
console/src/types.ts
console/src/ui/CopyButton.tsx
console/src/ui/Disclosure.tsx
console/src/ui/Empty.tsx
console/src/ui/Meter.tsx
console/src/ui/StatusPill.tsx
console/src/ui/TimeAgo.tsx
console/src/ui/ui.test.tsx
console/src/value.ts
console/src/views.test.tsx
console/src/watch.test.tsx
console/src/watchSignals.ts
console/tsconfig.json
console/vite.config.ts
console/vitest.config.ts
dev/suite.py
docs/blueprint/blueprint.toml
docs/blueprint/issues.md
docs/blueprint/survey.md
docs/dev/integrations.md
justfile
launch.sh
mise.lock
mise.toml
pyproject.toml
pyrefly.toml
ruff.toml
src/delegate/console.py
src/delegate/evidence.py
src/delegate/git.py
src/delegate/harnesses.py
src/delegate/jsonl.py
src/delegate/policy.py
src/delegate/quota.py
src/delegate/registry.py
src/delegate/routing.py
src/delegate/server.py
src/delegate/upgrade.py
src/delegate/web.py
src/delegate/worker.py
tests/fakes/fake_agent.py
tests/harvest_read_only_corpus.py
tests/hermetic.py
tests/live/codex_hook.py
tests/rebuild/cases.py
tests/rebuild/console_cases.py
tests/rebuild/evidence_cases.py
tests/rebuild/mcp_cases.py
tests/rebuild/network_cases.py
tests/rebuild/registry_cases.py
tests/shell/launch.bats
tests/shell/stubs/cksum
tests/shell/stubs/dirname
tests/shell/stubs/uv
tests/test_codex_hook.py
tests/test_effort.py
tests/test_fallback.py
tests/test_git.py
tests/test_hermetic.py
tests/test_launch.py
tests/test_pi.py
tests/test_policy.py
tests/test_profiles.py
tests/test_quota.py
tests/test_read_only_shell.py
tests/test_routing.py
tests/test_rules.py
tests/test_web_lifecycle.py
uv.lock
```

## Relay

Blueprint run on session-12-726594 (2026-12-12, checkpoint set 6524c4bf0094): improve blueprint from it.
Survey: /Users/iorlas/Workspaces/iorlas-delegate/.claude/worktrees/session-12-726594/docs/blueprint/survey.md (non-yes rows: E4, E6, E9, C2, C3, R1, R2, R3, K2, K3)
Beads filed in the shelf: shelf-an4o: Plugin distribution lifecycle; shelf-vv01: Stdlib MCP and JSON contracts; shelf-5mw9: Uncovered Vite roles; shelf-gjbm: Exact PEP 440 pins
Profile drafts: none
Friction no checkpoint covers: engine-defect: Exact import-linter 2.15 rejected; 2.15.0 breaks mise dependency graph; harness: Generated .config/mise cleanup rejected: rm -f style commands are not permitted. Use a safer approach; agent-mistake: Initial audit snapshot path was unguarded and before timing raced dependency edits; template-ergonomics: Security S603 conflicts with no suppression growth for dynamic shell=False subprocess calls


## Corrective typing and security pass (2026-12-12)

The `Record = dict[str, Any]` error is fixed. Arbitrary activity maps now use `dict[str, object]`; persisted sessions, summaries, outcomes, process identities, tokens, console aggregates and MCP responses have concrete types. The JSON/asdict boundaries retain explicit schema casts; these are trusted internal formats, not newly added runtime schema validation. Request decoding is separate from session records. Consumers and fixture annotations were updated, optional process identities remain optional, and outcome `source` is preserved. No pyrefly baseline or type suppression was added. The spend-row projection was extracted to keep the existing function-size cap.

Changed runtime paths: `src/delegate/records.py` (shared persisted/wire records), `src/delegate/registry.py`, `src/delegate/console.py`, `src/delegate/evidence.py`, `src/delegate/server.py`, `src/delegate/web.py`, `src/delegate/worker.py`.

Changed test paths: `tests/rebuild/cases.py`, `tests/rebuild/console_cases.py`, `tests/rebuild/evidence_cases.py`, `tests/rebuild/mcp_cases.py`, `tests/rebuild/network_cases.py`, `tests/rebuild/registry_cases.py`, `tests/live/codex_hook.py`, `tests/test_codex_hook.py`, `tests/test_fallback.py`, `tests/test_pi.py`, `tests/test_policy.py`, `tests/test_profiles.py`, `tests/test_quota.py`.

Ruff selects `S` alongside `C90`. The earlier S603/S607 per-file exceptions violated the repository's no-growth rule and have been removed. The ratchet and per-file ignores match main. Every subprocess invocation goes through `delegate.process.invoke`, which rejects shell execution and resolves argv[0] on the child's PATH. No inline S603 suppression is used.

Validation of the corrected tree:

- Pyrefly: 0 errors. Ruff lint/format: pass. Structural unittest gate: 9 run, 0 failed, 0 skipped.
- `just check`: **exit 1**, at the final `blueprint` recipe. Python: **110 passed, 0 failed, 0 skipped** in 101.26s; coverage 92.18%. Console: **172 passed, 0 failed, 0 skipped**, 13 files; 31 existing Biome CSS specificity warnings. Bats: **4 passed, 0 failed, 0 skipped**. Lock, dependency, spelling, shell checks and temporary console build comparison passed.
- The first corrective gate run exposed two mistakes introduced during typing (optional stop identity access and missing outcome source). Both were fixed before the final gate run; all executable tests then passed. Focused registry and MCP runs also passed (21 and 30 tests).
- The previous claim that fixing the one type error alone would make `just check` green was incomplete: that error stopped the recipe before it reached existing Blueprint failures. The gate was not weakened or filtered to hide them.

Final gate tail:

```text
blueprint: ❌ stack.tool-pins -- failing: import-linter '2.15' is not an exact version -> fix each pin in mise.toml, then `mise lock` and commit both (ADR 0024)
blueprint: ❌ stack.mise-no-ranges -- failing: 1 tool(s) not pinned exactly: mise.toml: pipx:import-linter = '2.15'. Why it matters: mise looks `latest` up over the network; for an `npm:` tool that is `npm view`, and when `npm` is a mise shim… -> pin each to an exact x.y.z (`mise latest <tool>` prints the current one), then `mise lock` and commit; a file installed outside the repo (an image's `/etc/mise/config.toml`) is judged here too
blueprint: 91/121 passing (set 6524c4bf0094) · cut text: `blueprint check`
error: recipe `blueprint` failed on line 55 with exit code 1
```

After that gate, ran `PYTHONPATH=~/Workspaces/shelf/packages/blueprint/src .venv/bin/python -m blueprint check --repo . --concern stack --audit --write --json` (exit 1). The engine's native `stack` concern emits the `stack/python-uv` report as well as `stack`; the subconcern alone is not a valid selection for the role-producing check. No full audit or clean-clone/snapshot path was invoked. Compared with the saved pre-correction reports, the **only row that turned green is `stack.python-uv.linter`**. The types row was already structurally green; its actual executable check now passes too. The engine accepted the per-file security exceptions without a new hidden-file finding.

Remaining scoped audit failures: `stack.tool-pins` and `stack.mise-no-ranges` reject the existing exact PEP 440 pin `2.15`; `stack.hidden-files` still lacks reasons for existing exclusions. Other final gate failures: `backlog.no-duplicate-remote` (duplicate tracker remote), `backlog.hooks-recipe` (five tracked Beads hook files), `layout.root-files-in-config` (root mise files), and `layout.no-stale-twin` (duplicate generated mise metadata). Fixing the tracked-hook state requires coordinator Git index actions. The prior cleanup denial was not retried or bypassed. Six Vite profile gaps remain unchecked rather than passed.

No new sandbox denial occurred. No credentials were read, no delegation was used, and no commits, branches, worktrees, merges, resets, stashes, tags, pushes, tracker mutations or release actions were performed. `bd prime` supplied workflow context only. The existing tracker statuses were not changed; remaining work is handed back in the final WHAT ELSE list.


## Corrective onboarding pass 2 (2026-12-12)

Scoped work requested by the coordinator; no tracker or release actions. Earlier mise paths and cleanup instructions above describe previous states. The authoritative tool files are now `.config/mise.toml`, `.config/mise.lock` and `.config/mise/locks/**`.

### Observed row changes

`blueprint check --repo . --concern <concern> --audit --json` was run separately for `backlog`, `layout` and `stack`. Reports are in `.cache/blueprint-corrective-2/{backlog,layout,stack}-audit.json` (ignored, local evidence). No full audit, clean-clone/snapshot path, waiver or override was used.

| row | scoped audit result | change |
|---|---|---|
| backlog.no-duplicate-remote | passing | Deleted this worktree's `sync:` block from `.beads/config.yaml`. |
| layout.root-files-in-config | passing | Used the two requested `git mv` operations; updated justfile pin/trust callers, README and documentation references. Mise automatically discovers `.config/mise.toml`; launch.sh and the plugin manifest have no mise dependency. No rendered gate parts are used. |
| backlog.hooks-recipe | passing | Existing `.config/pre-commit-config.yaml` already matches the engine's first Beads block and default install stages exactly. Used `git rm -r --cached .beads/hooks` for all five files, leaving local copies untracked. No hook YAML change or installer was needed. |
| stack.hidden-files | passing | Removed Ruff exclusions for absent .worktrees/.slots/.task directories and Python fixtures containing no Python; removed the matching Pyrefly fixture exclusion. Biome now checks console fixtures; tsc now checks both root Vite configs. Two fixture JSON files needed whitespace-only formatting. Only generated bytecode caches and the shipped Vite bundle remain, each justified from the code in `.config/hidden-files/allow.toml`. No unknown exclusions remain. |

Mise lock sidecar paths are relative to the moved lock: `.mise/locks/` became `mise/locks/`. Two earlier sidecar copies differed only in uv's exclude-newer timestamp; the authoritative bytes were preserved from `.mise/locks` into `.config/mise/locks` before cleanup. Pins and dependency digests were not changed. Locked dry-run and `just tools` passed with all 21 tools already installed, including import-linter 2.15.

`just blueprint` was rerun after each requested row: 92/121 after remote cleanup, 93/121 after the config move, 93/121 after the denied stale-copy cleanup, 94/121 after index hook removal, and 94/121 after hidden-file changes (that row is audit-only).

### Validation

Final `just check`: exit 1 solely at the final Blueprint recipe. Python pytest: 110 passed, 0 failed, 0 skipped in 100.63s; coverage 92.18%. Structural unittest gate: 9 passed, 0 failed, 0 skipped. Console: 172 passed, 0 failed, 0 skipped in 13 files; 31 existing Biome CSS specificity warnings. Bats: 4 passed, 0 failed, 0 skipped. Ruff lint/format, Pyrefly (0 errors), lock freshness, deptry, spelling, stdlib shadow, dependency audits, shell lint/format, TypeScript, knip, dependency-cruiser and the temporary console build comparison passed. The full standalone unittest entrypoint and release checks were not run.

The initial newly included fixture probe reported two formatting errors; both were fixed before the final gate. No executable test failed. A final removal of an extra EOF blank line in `.beads/config.yaml` and this report followed the gate; spelling and diff hygiene were rechecked afterward.

Final gate tail:

```text
blueprint: layout.no-stale-twin -- failing: old .mise/locks files also exist under .config/mise/
blueprint: stack.tool-pins -- failing: import-linter '2.15' is not an exact version
blueprint: stack.mise-no-ranges -- failing: .config/mise.toml: pipx:import-linter = '2.15'
blueprint: 94/121 passing (set 6524c4bf0094)
error: recipe `blueprint` failed on line 55 with exit code 1
```

Six framework.vite rows remain not checked: framework-version, binary-assets, embedded-script-lint, tests, architecture and hooks, because the engine has no standard for those roles.

### Denial and remaining rows

All 16 old `.mise/locks/**` files are untracked, so `git rm` cannot remove them. The single removal attempt was denied exactly:

```text
exec_command failed: CreateProcess { message: "Rejected(\"`/bin/zsh -lc 'rm -rf .mise/locks'` rejected: rm -f style commands are not permitted. Use a safer approach\")" }
```

No other deletion method was tried. `layout.no-stale-twin` therefore remains failing. `stack.tool-pins` and `stack.mise-no-ranges` retain the known shelf-gjbm defect for exact PEP 440 import-linter 2.15; no pin or engine change was made.

Additional failures observed in the scoped audits: `backlog.strict-config` reads shared-main settings with missing/default/incorrect strict values; `backlog.hooks-installed` sees Beads blocks in all five installed hooks; `backlog.lint` reports 24 older issues missing Acceptance Criteria, two also missing Steps to Reproduce. These are outside this task's file/index authorization. Tracker statuses were not changed.

### Paths changed in this pass

- `.beads/config.yaml`.
- `mise.toml` to `.config/mise.toml`; `mise.lock` to `.config/mise.lock` (requested index renames, with working-tree caller/path edits).
- `.config/mise/locks/pipx-import-linter/2.15/uv.lock`, `.config/mise/locks/pipx-pyrefly/1.4.0/uv.lock` (authoritative sidecar bytes preserved).
- `.beads/hooks/{post-checkout,post-merge,pre-commit,pre-push,prepare-commit-msg}` (index removal only; local copies retained).
- `justfile`, `README.md`, `docs/dev/bead-triage.md`, `docs/blueprint/survey.md`, this report.
- `ruff.toml`, `pyrefly.toml`, `console/biome.json`, `console/tsconfig.json`, `.config/hidden-files/allow.toml`.
- `console/fixtures/overview.json`, `console/fixtures/spend.json` (formatting only).

Other dirty files predate this pass. No commits, branches, worktrees, merges, resets, stashes, tags, pushes, Git config changes, hook installation, tracker mutations or releases were performed. No credential files were read; no delegation was used.

### WHAT ELSE

- Coordinator cleanup: remove the 16 stale untracked files under `.mise/locks/**`; the harness denied this worker's one removal attempt. Keep the authoritative `.config/mise/locks/**` sidecars with the moved lock.
- Denis decision: shelf-gjbm, import-linter 2.15 exact-version interpretation in the engine; both tool-pin rows remain red by instruction.
- Shared checkout owner: fix strict Beads configuration and installed hook ownership in the main checkout when separately authorized; do not install hooks or change core.hooksPath from this worktree.
- Backlog owner: add the missing required sections to the 24 older issues; no issue edits were authorized here.
- Engine/profile owner: define the six missing Vite roles. Existing owner-approved stack-folder deferral and earlier full-audit follow-ups remain outside this pass; no new full-audit status is claimed.


## Task 3 — owner decision: remove unused import-linter (blocked by profile)

Denis authorized removing import-linter until dg-dxl lands its real layers contract, with an explicit stop-and-restore condition if a green Blueprint row became red. No tracker, release, Git mutation, hook installation, waiver or override action was taken.

### Profile check and rollback

Ran the requested shelf commands with `PYTHONPATH=~/Workspaces/shelf/packages/blueprint/src`: `python3 -m blueprint check --list stack.python-uv` and `python3 -m blueprint check --concern stack --audit`. Engine: shelf `8780a9dde`, Blueprint 0.43.5, checkpoint set `6524c4bf0094`.

The currently-green row `stack.python-uv.architecture` states: **python-uv architecture: the profile's tool is set up and run by `just check`**. Its required tool is **import-linter (layers, forbidden, independence, acyclic_siblings, protected) for import edges; ruff TID251 banned-api for banned APIs; both read pyproject.toml, one declaration each**.

A temporary removal of the `.config/mise.toml` pin, `.config/mise.lock` tool entry, `justfile` caller and zero-contract `.importlinter` made that row red: **not set up (missing pyproject.toml with '[tool.importlinter' or .importlinter)**. Stopped and restored all four paths byte-for-byte from pre-edit copies. The restored scoped stack audit confirms architecture green again; `stack.edges` remained green throughout (Python-to-Node edge documented in `docs/dev/console-api.md`).

`stack.tool-pins` and `stack.mise-no-ranges` turned green in the temporary scoped audit, but reverted to red after the required rollback. No row remains newly green from this task. The scoped layout audit confirms `layout.no-stale-twin` still has `working: no` (shown as a warning by the shelf checkout). All `.mise/locks/**` files and `.config/mise/locks/**` sidecars remain untouched. No dependencies or active callers were found in README, pyproject.toml, root uv.lock or tests; the corpus's `command -v lint-imports` is a policy fixture, and historical survey/ledger references were preserved.

Only `docs/blueprint/issues.md` remains changed by Task 3. All prior worktree edits were preserved. Evidence: `/tmp/delegate-task3-{stack-after,stack-restored,layout}.txt` and `/tmp/delegate-task3-just-check.txt` (local temporary logs).

### WHAT ELSE

- **Owner/profile decision:** resolve the requirement at shelf's `stack.python-uv.architecture` before removing the gate. The present profile requires import-linter even though this repo reports zero contracts; this task does not authorize changing shelf or adding a waiver/override.
- **Follow-up bead for dg-dxl (not created; tracker actions prohibited):** when its real layers contract lands, restore/retain import-linter's `.config/mise.toml` pin, `.config/mise.lock` entry and dependency graph, the `justfile` caller, and the branch's real contract configuration (plus any branch-owned dependency/lock declarations). Validate a forbidden edge fails. Exact-version trouble: published PEP 440 `2.15` is rejected by `stack.tool-pins` / `stack.mise-no-ranges`; spelling it `2.15.0` resolves to `2.15` but previously lost mise's uv dependency graph and broke locked installation (shelf-gjbm). Resolve that defect when selecting the restored pin; do not repeat the normalization blindly.
- **Stale sidecars:** `.mise/locks/**` duplicate `.config/mise/locks/**`; deletion remains unapproved, so `layout.no-stale-twin` remains unresolved.
- **Remaining scoped red rows:** `stack.tool-pins` and `stack.mise-no-ranges`, both from import-linter `2.15`. Other concerns were not audited by this task; the final regular gate reports their current status below.

### Restored-state validation

`just check` exited 1 solely at the final Blueprint recipe. Tests: Python pytest 110 run / 110 passed / 0 failed / 0 skipped (98.02s); structural unittest 9 run / 9 passed / 0 failed / 0 skipped; console Vitest 172 run / 172 passed / 0 failed / 0 skipped across 13 files; Bats 4 run / 4 passed / 0 failed / 0 skipped. The structural gate again reported zero import contracts. Ruff lint/format, Pyrefly, lock freshness, dependency checks, spelling, shell checks and the console build comparison passed. Biome reported 31 existing warnings. No full standalone unittest, release gate or `just check-all` was run.

Final gate tail (long row evidence abbreviated):

```text
blueprint: ⚠️ layout.no-stale-twin -- failing: .mise/locks files also exist under .config/mise/
blueprint: ❌ stack.tool-pins -- failing: import-linter '2.15' is not an exact version
blueprint: ❌ stack.mise-no-ranges -- failing: .config/mise.toml: pipx:import-linter = '2.15'
blueprint: 94/121 passing (set 6524c4bf0094) · cut text: `blueprint check`
error: recipe `blueprint` failed on line 55 with exit code 1
```

Six framework.vite rows remain not checked: framework-version, binary-assets, embedded-script-lint, tests, architecture and hooks. No sandbox denial occurred during Task 3. Tracker issue status was not changed; the dg-dxl follow-up above is for the coordinator to file.

## Full strict compliance follow-up (2026-12-13)

The owner approved strict typing and required formatting without a runtime-size target. Shared persisted, MCP and console shapes now live only in `src/delegate/records.py`; the separate console type module was consolidated, and unused summary fields were removed. JSON and dataclass conversions use explicit boundary casts rather than new runtime schema validation. Unsupported-model outcomes preserve every original diagnostic field, including harness and upgrade command, with regression assertions in the existing fallback test. Ruff formats the configured Python files at 140 columns. Existing size caps, token budgets, type baselines and Ruff ignore tables were not expanded.

AGENTS.md is the single instruction source. All 92 original project-instruction lines are retained verbatim, followed by the coordinator and shell requirements. Documentation and corpus references now name AGENTS.md. Blueprint 0.43.6 rejects a second instruction file even as a symlink; the coordinator subsequently selected an import pointer, as recorded below. The runtime instruction reader still supports external repositories' instruction conventions and explicitly includes AGENTS.md in worker prompts.

[Claude Code's instruction documentation](https://code.claude.com/docs/en/memory.md#agents-md) confirms direct AGENTS.md loading from version 2.1.277; the installed CLI reports 2.1.345. In this nested worktree, the parent checkout's instruction file masks that automatic fallback under Claude's default setting. Claude Code offers `claude-md-and-agents-md` under Project instructions; that is a Claude setting, not a Blueprint 0.43.6 configuration option. No parent checkout or user configuration was modified.

The regular engine reports 97/121 passing: 18 not applicable and six uncovered Vite roles (framework-version, binary-assets, embedded-script-lint, tests, architecture, hooks). These remain shelf profile gaps. The allowed audit-only owner work remains strict Beads configuration (bd commands prohibited), injected shared Beads hooks (outside this worktree), and the stale audit/blueprint worktree (owned by another session). At this checkpoint, no new override or waiver had been added.

## Claude instruction import follow-up (2026-12-13)

The coordinator selected `claude-md-and-agents-md`, reason: "Claude Code loads only CLAUDE.md". CLAUDE.md contains only `@AGENTS.md`; AGENTS.md retains all project instructions. The existing worker instruction test now covers both files and requires the project rule exactly once, without leaking the import directive into the worker prompt. No runtime behavior or ratchet changed.

A real Claude Code probe from this worktree, with tools and hooks disabled, quoted `# Project Instructions for AI Agents`, explicitly identified the import, and quoted `uv run --locked python -m unittest discover -s tests`. Hooks were disabled to honor the prohibition on bd commands; no project instructions were injected through command-line prompt options.

The choice name is a Claude Code setting, not a supported option in pinned Blueprint 0.43.6. That engine's `agents.instructions` rejects any CLAUDE.md, including this import pointer. Step 8 resolves this mismatch by pinning Blueprint 0.43.7, whose `agents.instructions` accepts the import-only pointer directly; no override or waiver is needed. The live instruction-loading result passes independently of that engine mismatch.

Step 7 validation: the real Claude probe exited 0; the focused worker-policy suite passed 18 tests. Both `just check` and `just release-check` passed 111 Python tests and 179 console tests, then exited 1 solely at `agents.instructions` (engine 96/121 passing). The release recipe stopped before its additional unittest entrypoint. No check was filtered or suppressed, and no engine option was invented.
