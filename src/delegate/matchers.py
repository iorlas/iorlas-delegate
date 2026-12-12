"""Worker secret and shell-text matchers."""

import posixpath
import re
import shlex

# Paths a worker must never touch: credentials outside the repo and .env files in it (.env.example and kin are fine). A tripwire for
# accidents and lazy injections, not a boundary: a determined worker can spell a path so it does not match.
SECRET_RE = re.compile(
    r"\.ssh\b|\.gnupg\b|\.aws\b|\.azure\b|\.config/gh\b|\.docker/config\.json|\.netrc\b|\.git-credentials\b|"
    r"\.codex/auth\.json|Library/Keychains|(?<![\w.-])\.env(?:\.(?!(?:example|sample|template|dist)\b)[\w-]+)?(?![\w.-])"
)
SHELLS = {"sh", "bash", "zsh", "dash"}
EXCL_OPTS = {"-g", "--glob", "--iglob", "--exclude", "--exclude-dir", "--exclude-from"}
EXCL_PATH_OPTS = {"-path", "-ipath", "-name", "-iname", "-wholename", "-iwholename", "-regex", "-iregex"}
QUIET_REDIRECT_RE = re.compile(r"\d?>&\d|&?\d?>\s*/dev/null")
WRITES_RE = re.compile(r"`|\$\(|[<>]\(|>")
HEREDOC_TOKEN_RE = re.compile(
    r"\\[\s\S]|'[^']*'|\"(?:\\.|[^\"\\])*\"|"
    r"(?P<doc>(?<!<)<<(?!<)(?P<tabs>-)?[ \t]*(?P<word>(?:\\.|'[^']*'|\"(?:\\.|[^\"\\])*\"|[^\s<>;&|'\"\\])+))|\n"
)
SHELL_KEYWORDS = {"in", "do", "done", "then", "fi", "if", "elif", "else", "while", "until", "time", "{", "}", "!"}
ASSIGNMENT_RE = re.compile(r"[a-zA-Z_][a-zA-Z_0-9]*=")
SHELL_C_RE = re.compile(r"-[a-z]*c[a-z]*")
EXCLUDE_WORD_RE = re.compile(r"--exclude(?:-dir|-from)?=|(?:--i?glob=|-g)!")
EXCLUDE_PATHSPEC_RE = re.compile(r":(?:!|\(exclude\))")
SED_PRINT_RE = re.compile(r"\s*(?:(?:\d+|\$)(?:,(?:\d+|\$))?)?[pP]\s*(?:;\s*(?:(?:\d+|\$)(?:,(?:\d+|\$))?)?[pP]\s*)*")


def sed_print_only(args: list[str]) -> bool:
    """Only inline print scripts; external scripts and sed's exec/write commands never qualify as readers."""
    scripts: list[str] = []
    i = 0
    while i < len(args):
        word = args[i]
        if word in ("-e", "--expression"):
            i += 1
            if i == len(args):
                return False
            scripts.append(args[i])
        elif word.startswith("--expression="):
            scripts.append(word.partition("=")[2])
        elif word.startswith("-e"):
            scripts.append(word[2:])
        elif word in ("-n", "--quiet", "--silent", "-E", "-r"):
            pass
        elif word.startswith("-"):
            return False
        elif not scripts:
            scripts.append(word)
        i += 1
    return bool(scripts) and all(SED_PRINT_RE.fullmatch(script) for script in scripts)


def unwrap(cmd: str, depth: int = 3) -> str:
    """The script inside `sh|bash|zsh -c/-lc "<script>"` (nested up to `depth` times), else `cmd` unchanged."""
    for _ in range(depth):
        try:
            t = shlex.split(cmd)
        except ValueError:
            return cmd
        i = next((k for k, x in enumerate(t[1:], 1) if SHELL_C_RE.fullmatch(x)), 0)
        if not (t and posixpath.basename(t[0]) in SHELLS and i and all(x.startswith("-") for x in t[1:i]) and i + 1 < len(t)):
            return cmd
        cmd = t[i + 1]
    return cmd


def without_excluded(text: str) -> list[str] | None:
    """`text` as shell words with the arguments that keep a path OUT of a search removed (quote splicing collapsed); None if unparsable."""
    try:
        lexer = shlex.shlex(unwrap(text), posix=True, punctuation_chars="<>")
        lexer.whitespace_split = True
        t = list(lexer)
    except ValueError:
        return None
    out: list[str] = []
    prev, prev2 = "", ""
    for x in t:
        glob_excl = prev in EXCL_OPTS
        path_excl = prev in EXCL_PATH_OPTS and prev2 in ("-not", "!")
        inline = EXCLUDE_WORD_RE.match(x)
        if not (
            glob_excl
            or path_excl
            or inline
            or x in EXCL_OPTS
            or EXCLUDE_PATHSPEC_RE.match(x)
            or x in ("-not", "!")
            or (x in EXCL_PATH_OPTS and prev in ("-not", "!"))
        ):
            out.append(x)
        prev2, prev = prev, x
    return out


def secret_hit(text: str | None) -> str | None:
    """Match path arguments, never source text, heredoc bodies or search patterns."""
    try:
        text, _, substitutions = shell_text(unwrap(text or ""))
    except ValueError:
        return None  # Malformed shell text is not hard evidence of a secret-path argument.
    return next((hit for inner in substitutions if (hit := secret_hit(inner))), None) or _secret_path_arguments(text)


def _secret_path_arguments(text: str) -> str | None:
    cwd = ""
    for segment in split_unquoted(text):
        words = without_excluded(segment)
        if not words:
            continue
        name = posixpath.basename(words[0])
        if name in {"echo", "printf"}:
            # Output text is data, but a redirection target is still a path.
            words = words[next((i + 1 for i, word in enumerate(words) if word in {"<", ">", ">>", "<>"}), len(words)):]
        elif name in {"rg", "grep", "egrep", "fgrep"}:
            words = search_paths(words[1:])
        for word in words:
            path = word.partition("=")[2] if word.startswith("-") and "=" in word else word
            path = path.replace("${HOME}/", "$HOME/")
            if any(c in path for c in "\n\r\t'\"(){};") or (" " in path and not path.startswith(("/", "~/", "$HOME/"))):
                continue
            path = posixpath.normpath(posixpath.join(cwd, path))
            for match in SECRET_RE.finditer(path):
                if (match.start() == 0 or path[match.start() - 1] == "/") and path[match.end():match.end() + 1] in {"", "/"}:
                    return match.group()
        if name == "cd" and len(words) == 2:
            cwd = posixpath.normpath(posixpath.join(cwd, words[1]))
    return None


def search_paths(words: list[str]) -> list[str]:
    """Remove search expressions; retain file arguments, including pattern-file reads."""
    paths = []
    pattern = False
    option = ""
    for word in words:
        if option:
            if option in {"-f", "--file"}:
                paths.append(word)
            pattern = pattern or option in {"-e", "--regexp", "-f", "--file"}
            option = ""
        elif word in {"-e", "--regexp", "-f", "--file", "-A", "-B", "-C", "-m", "--max-count"}:
            option = word
        elif word.startswith(("--regexp=", "-e")):
            pattern = True
        elif word.startswith(("--file=", "-f")):
            paths.append(word[2:] if word.startswith("-f") else word.partition("=")[2])
            pattern = True
        elif not word.startswith("-"):
            if pattern:
                paths.append(word)
            pattern = True
    return paths


def split_unquoted(text: str, case_ends: bool = False) -> list[str]:
    """`text` cut at | || && ; and newlines that are not inside quotes or escaped: a separator in a quoted word stays in the word."""
    out: list[str] = []
    cur: list[str] = []
    quote = ""
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\" and quote == '"' and i + 1 < len(text):
                cur.append(c)
                i += 1
                c = text[i]
            elif c == quote:
                quote = ""
        elif c == "\\" and i + 1 < len(text):
            cur.append(c)
            i += 1
            c = text[i]
        elif c in "'\"":
            quote = c
        elif c in "|;&\n":
            out.append("".join(cur))
            cur = []
            if case_ends and c == ";" and text[i + 1 : i + 2] == ";":
                out.append(";;")
                i += 2
                continue
            i += 2 if text[i + 1 : i + 2] == c and c in "|&" else 1
            continue
        cur.append(c)
        i += 1
    out.append("".join(cur))
    return out


def _consume_case_grammar(tokens: list[str], cases: list[bool]) -> list[str] | None:
    """Consume a case header, arm pattern or terminator, updating the nested arm state."""
    if tokens[0] == "esac":
        if cases:
            cases.pop()
        return tokens[1:]
    if tokens[0] == "case":
        cases.append(True)
        return tokens[tokens.index("in") + 1:] if "in" in tokens else []
    if cases and cases[-1]:
        if ")" not in tokens:
            return []
        cases[-1] = False
        return tokens[tokens.index(")") + 1:]
    return None


def _consume_shell_grammar(tokens: list[str], segment: str, cases: list[bool]) -> list[str] | None:
    """Consume one grammar prefix; None marks the start of command words."""
    case_tokens = _consume_case_grammar(tokens, cases)
    if case_tokens is not None:
        return case_tokens
    word = tokens[0]
    if word in {"for", "select"}:
        return []
    if word == "function" or (len(tokens) > 1 and tokens[1] == "()"):
        return tokens[2:]
    if word in SHELL_KEYWORDS or ASSIGNMENT_RE.match(word) or word in {"(", ")", "()"}:
        return tokens[1:]
    return _arm_or_glob(tokens, segment)


def _arm_or_glob(tokens: list[str], segment: str) -> list[str] | None:
    """A bare case arm like `*.js)` or a glob pattern is grammar, not a command."""
    if re.match(r"\s*\(?[^\s'\"()]+\)", segment) and ")" in tokens:
        return tokens[tokens.index(")") + 1:]
    if tokens[0].endswith(")") or any(c in tokens[0] for c in "*?["):
        return []
    return None


def pieces(cmd: str) -> list[list[str]] | None:
    """Command words with assignments and shell grammar removed; None when quoting cannot be parsed.

    Case arms span pipe-separated patterns and end at `)`, with `;;` starting the next arm.
    This small text filter does not attempt to validate shell syntax.
    """
    out = []
    cases: list[bool] = []
    for seg in split_unquoted(QUIET_REDIRECT_RE.sub(" ", unwrap(cmd)), case_ends=True):
        if seg == ";;":
            if cases:
                cases[-1] = True
            continue
        try:
            lexer = shlex.shlex(seg, posix=True, punctuation_chars="()")
            lexer.whitespace_split = True
            t = list(lexer)
        except ValueError:
            return None
        while t:
            remaining = _consume_shell_grammar(t, seg, cases)
            if remaining is None:
                break
            t = remaining
        if t:
            out.append(t)
    return out


def strip_heredocs(text: str) -> str:
    """Keep shell headers and discard bodies through exact delimiter lines, in declaration order."""
    out: list[str] = []
    pending: list[tuple[str, bool]] = []
    pos = 0
    while match := HEREDOC_TOKEN_RE.search(text, pos):
        out.append(text[pos:match.end()])
        pos = match.end()
        if match.group("doc"):
            pending.append((shlex.split(match.group("word"))[0], bool(match.group("tabs"))))
        elif match.group() == "\n":
            for delimiter, tabs in pending:
                pos = _heredoc_end(text, pos, delimiter, tabs)
            pending.clear()
    return "".join(out) + text[pos:]


def _heredoc_end(text: str, pos: int, delimiter: str, tabs: bool) -> int:
    for line in text[pos:].splitlines(keepends=True):
        pos += len(line)
        if (line.lstrip("\t") if tabs else line).removesuffix("\n") == delimiter:
            break
    return pos


class _ShellText:
    """Separate executable substitutions and unquoted operators from shell arguments."""

    def __init__(self, text: str):
        self.text = text
        self.pos = 0
        self.substitutions: list[str] = []

    def substitution(self, closing: str, width: int) -> str:
        self.pos += width
        start = self.pos
        # Balance the inner shell without exporting its substitutions to the outer shell.
        inner = _ShellText(self.text[start:])
        inner.scan(closing)
        self.pos = start + inner.pos
        self.substitutions.append(self.text[start:self.pos - 1])
        return "''"

    def single_quote(self) -> str:
        end = self.text.find("'", self.pos + 1)
        if end < 0:
            raise ValueError("unterminated quote")
        word = self.text[self.pos:end + 1]
        self.pos = end + 1
        return word

    def scan(self, closing: str = "", quoted: bool = False) -> tuple[str, str]:
        shell: list[str] = []
        exposed: list[str] = []
        while self.pos < len(self.text):
            char = self.text[self.pos]
            if char == closing:
                self.pos += 1
                return "".join(shell), "".join(exposed)
            if char == "\\":
                word = self.text[self.pos:self.pos + 2]
                self.pos += len(word)
                visible = " " * len(word)
            elif self.text.startswith("$(", self.pos) or char == "`":
                word = self.substitution(")" if char == "$" else "`", 2 if char == "$" else 1)
                visible = " "
            elif char == "'" and not quoted:
                word, visible = self.single_quote(), " "
            elif char == '"' and not quoted:
                self.pos += 1
                body, _ = self.scan('"', quoted=True)
                word, visible = '"' + body + '"', " "
            elif char == "(" and not quoted:
                self.pos += 1
                body, operators = self.scan(")")
                word, visible = "(" + body + ")", "(" + operators + ")"
            else:
                word, visible = char, " " if quoted else char
                self.pos += 1
            shell.append(word)
            exposed.append(visible)
        if closing:
            raise ValueError("unterminated shell region")
        return "".join(shell), "".join(exposed)


def shell_text(cmd: str) -> tuple[str, str, list[str]]:
    """Shell commands, exposed operators, and substitution bodies, excluding heredoc data."""
    scanner = _ShellText(strip_heredocs(cmd))
    shell, exposed = scanner.scan()
    return shell, exposed, scanner.substitutions


def writes_or_substitutes(cmd: str, *, check_substitutions: bool = True) -> bool:
    """Detect exposed redirects or substitutions; recursive callers can classify substitutions separately."""
    try:
        _, exposed, substitutions = shell_text(cmd)
    except ValueError:
        return True
    return bool((check_substitutions and substitutions) or WRITES_RE.search(QUIET_REDIRECT_RE.sub(" ", exposed)))


def name_of(word: str) -> str:
    return posixpath.basename(word)
