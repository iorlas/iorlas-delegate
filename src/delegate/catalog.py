"""Default aliases, models and tier order; machine-local changes belong in models.json."""

MODELS = {
    "codex": {"sol": ("gpt-6.1-sol", "", ""), "luna": ("gpt-6-luna", "", ""), "astra": ("gpt-6.3-astra", "", "")},
    "deepseek": {"deepseek": ("opencode/deepseek-v4.1-flash-free", "", "")},
    "grok": {"grok": ("xai/grok-4.7", "", "")},
    "claude": {
        "sonnet": ("claude-sonnet-5-5", "", ""),
        "haiku": ("claude-haiku-5-5", "", ""),
        "opus": ("claude-opus-5-5", "", ""),
        "fable": ("fable", "", ""),
    },
    "opencode": {"opencode": ("", "", "")},
    "zai": {"glm": ("zai-coding-plan/glm-5.3", "", "")},
    "pi": {
        "pi": ("", "explicit only", ""),
        "qwen": ("m5/qwen4-oq4e", "low", ""),
        "qwen-open": ("m5/qwen4-uncensored", "low", "uncensored: not for unattended or write roles"),
    },
}

CAPACITY_NAMES = {"codex": "Codex", "claude": "Claude", "glm": "GLM", "grok": "Grok", "deepseek": "DeepSeek"}
CAPACITY_SOURCES = {"zai": "glm"}
PANE_LANES = ("codex", "claude", "glm", "grok")
PREMIUM_MODELS = {"codex": {"sol", "astra"}, "claude": {"sonnet", "fable"}}
SESSION_LIMITS = {"claude": {"five_hour": 300, "seven_day": 10080}}

TIERS = {
    "low": ["luna", "haiku", "deepseek", "grok", "glm"],
    "mid": ["sol", "sonnet"],
    # Sol first for the existing default, then Opus, Astra and Fable for independent capacity before alternate models.
    "high": ["sol", "opus", "astra", "fable"],
}

CATALOG = {alias: (name, model) for name, models in MODELS.items() for alias, (model, _, _) in models.items()}
EXPLICIT_TIERS = {alias: tier for models in MODELS.values() for alias, (_, tier, _) in models.items() if tier}
LANE_KINDS: dict[str, tuple[str, ...]] = {"claude": ("subscription", "api_key")}
TRAINING = {"pi": "no", "deepseek": "yes"}
TRAINING_VALUES = ("no", "yes", "unknown")
LOGIN_DIR_ENV = {"claude": "CLAUDE_CONFIG_DIR"}
LOGIN_COMMAND = {
    "codex": "codex login",
    "claude": "claude auth login",
    "opencode": "opencode auth login",
    "grok": "opencode auth login --provider xai (OpenCode login, not the Grok or Z.ai CLI)",
    "zai": "opencode auth login --provider zai (OpenCode login, not the Grok or Z.ai CLI)",
    "deepseek": "opencode auth login (free DeepSeek needs no login)",
    "pi": "pi auth login <provider> (Pi has its own provider login)",
}


def login_hint(harness: str, lane: bool = False) -> str:
    command = LOGIN_COMMAND[harness]
    if lane and harness in LOGIN_DIR_ENV:
        command = (
            f'{LOGIN_DIR_ENV[harness]}="<absolute-login-folder>" env -u ANTHROPIC_API_KEY -u ANTHROPIC_AUTH_TOKEN '
            f"-u CLAUDE_CODE_OAUTH_TOKEN {command}"
        )
    return "sign in: " + command
