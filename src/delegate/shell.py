"""Worker shell filters: git belongs to the coordinator; read-only steps only read."""

import shlex
from typing import Literal, NamedTuple

from .matchers import name_of, pieces, sed_print_only, shell_text, unwrap, writes_or_substitutes

# Non-write roles allow only reading commands; substitutions are recursively classified.
# Claude checks before execution; Codex checks stream events (which can race execution). This text filter is not an OS boundary.
READ_CMDS = {
    "cat",
    "read",
    "head",
    "tail",
    "wc",
    "ls",
    "rg",
    "grep",
    "egrep",
    "fgrep",
    "find",
    "sed",
    "sort",
    "uniq",
    "cut",
    "tr",
    "diff",
    "nl",
    "file",
    "stat",
    "pwd",
    "echo",
    "jq",
    "tree",
    "du",
    "basename",
    "dirname",
    "realpath",
    "which",
    "true",
    "false",
    "test",
    "cd",
    "git",
}
READ_GIT = {
    "diff",
    "log",
    "show",
    "status",
    "blame",
    "ls-files",
    "ls-tree",
    "rev-parse",
    "grep",
    "merge-base",
    "cat-file",
    "describe",
    "shortlog",
    "rev-list",
    "branch",
}
READ_ONLY_HELP = (
    "this step is read-only: Bash allows only reading commands (git diff/log/show/status/blame/grep/ls-files, rg, grep, cat, "
    "head, tail, ls, find without -exec/-delete, sed without -i, wc, sort, diff, jq), no output redirection or writes in $(...)."
)
GIT_LISTING = (
    "--list",
    "-l",
    "-a",
    "-r",
    "--show-current",
    "-v",
    "-vv",
    "--contains",
    "--merged",
    "--no-merged",
    "--points-at",
    "--format",
    "--sort",
)
GIT_CHANGING = ("commit", "push", "checkout", "switch", "merge", "rebase", "reset", "cherry-pick", "revert", "am", "pull")
FIND_RUNS = {"-exec", "-execdir", "-ok", "-okdir", "-delete", "-fprint", "-fprintf", "-fls"}
WRITE_CMDS = {"rm", "mv", "cp", "tee", "touch", "mkdir", "rmdir", "install", "chmod", "chown", "truncate", "ln", "dd"}


class ReadOnlyCheck(NamedTuple):
    kind: Literal["fatal", "unclassified", "ok"]
    detail: str = ""
    words: tuple[str, ...] = ()


def unsafe_options(name: str, args: list[str]) -> bool:
    """Reader options that launch programs or write files, including long-option abbreviations."""
    long = {
        "sort": ("--compress-program", "--output"),
        "rg": ("--pre", "--pre-glob", "--hostname-bin"),
        "git": ("--open-files-in-pager", "--ext-diff", "--textconv", "--output", "--exec-path"),
        "jq": ("--run-tests", "--in-place", "--library-path", "--from-file"),
        "diff": ("--output",),
    }
    short = {"sort": "o", "git": "O", "jq": "Lf"}
    for word in args:
        if word == "--":
            break
        option = word.partition("=")[0]
        if option.startswith("--") and any(x.startswith(option) for x in long.get(name, ())):
            return True
        if option.startswith("-") and not option.startswith("--") and any(c in short.get(name, "") for c in option[1:]):
            return True
    return False


def git_args(t: list[str]) -> list[str]:
    """Words after `git` and its -C/--no-pager/--git-dir options; the first is the subcommand."""
    args = t[1:]
    while (args and args[0] in ("-C", "--no-pager")) or (args and args[0].startswith("--git-dir")):
        args = args[2:] if args[0] == "-C" else args[1:]
    return args


def git_write(cmd: str) -> str | None:
    """The first git command in `cmd` that changes refs, the index's commits, worktrees or remotes (git is the coordinator's), else None.
    Listing forms pass: stash list/show, branch and tag listings, worktree list."""
    for t in pieces(cmd) or []:
        if name_of(t[0]) != "git":
            continue
        args = git_args(t)
        sub, rest = (args[0] if args else ""), args[1:]
        if (
            sub in GIT_CHANGING
            or (sub == "stash" and not (rest and rest[0] in ("list", "show")))
            or (sub == "worktree" and not (rest and rest[0] == "list"))
            or (
                sub in ("branch", "tag")
                and ((rest and not rest[0].startswith("-")) or any(x.startswith("-") and not x.startswith(GIT_LISTING) for x in rest))
            )
        ):
            return " ".join(t[:3])
    return None


def piece_problem(t: list[str]) -> str | None:
    """Why one command line (as words) is not a reading command, else None."""
    name = name_of(t[0])
    if name not in READ_CMDS:
        return f"`{name}` is not a reading command"
    if name == "find" and set(t) & FIND_RUNS:
        return "find may not run or delete"
    if name == "sed" and not sed_print_only(t[1:]):
        return "sed only allows inline print scripts"
    if unsafe_options(name, t[1:]):
        return f"{name} option may execute a program or write a file"
    return git_problem(t) if name == "git" else None


def git_problem(t: list[str]) -> str | None:
    args = git_args(t)
    sub = args[0] if args else ""
    if sub not in READ_GIT | {"stash", "tag", "worktree"}:  # also catches `git -c key=value ...`, which can run a program
        return f"git {sub} is not a reading command"
    if git_write(" ".join(shlex.quote(x) for x in t)):
        return f"git {sub} may only list"
    if any(x.startswith("--output") for x in args):
        return "--output writes a file"
    return None


def read_only_check(cmd: str) -> ReadOnlyCheck:
    """Classify once; pre-execution callers deny unknown commands, stream callers only report them."""
    cmd = unwrap(cmd)
    if writes_or_substitutes(cmd, check_substitutions=False):
        return ReadOnlyCheck("fatal", "output redirection or command substitution")
    cmd, _, substitutions = shell_text(cmd)
    checks = [read_only_check(inner) for inner in substitutions]
    if why := next((check.detail for check in checks if check.kind == "fatal"), None) or git_write(cmd) or foreign_process(cmd):
        return ReadOnlyCheck("fatal", why)
    ps = pieces(cmd)
    if ps is None:
        return ReadOnlyCheck("fatal", "unparsable command")
    unknown = list(dict.fromkeys(word for check in checks for word in check.words))
    for t in ps:
        name = name_of(t[0])
        if name not in READ_CMDS and name not in WRITE_CMDS:
            if name not in unknown:
                unknown.append(name)
            continue
        why = piece_problem(t)
        if why:
            return ReadOnlyCheck("fatal", why)
    if unknown:
        return ReadOnlyCheck("unclassified", f"`{unknown[0]}` is not a reading command", tuple(unknown))
    return ReadOnlyCheck("ok")


def foreign_process(cmd: str) -> str | None:
    """A worker may stop its own shell jobs, never someone else's processes."""
    try:
        cmd, _, substitutions = shell_text(unwrap(cmd))
    except ValueError:
        return None
    if why := next((why for inner in substitutions if (why := foreign_process(inner))), None):
        return why
    for words in pieces(cmd) or []:
        first = next(
            (i for i, word in enumerate(words) if not (word.partition("=")[1] and word.partition("=")[0].isidentifier())), len(words)
        )
        command = words[first:]
        if not command:
            continue
        name = name_of(command[0])
        args = [word for word in command[1:] if not word.startswith("-")]
        own_job = name == "kill" and args and all(word.startswith(("$!", "%")) for word in args)
        if name in {"kill", "killall", "pkill"} and not own_job:
            return "cannot stop processes this worker did not start"
    return None
