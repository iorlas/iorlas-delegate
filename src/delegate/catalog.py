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
    "claude": 'CLAUDE_CONFIG_DIR="<absolute-login-folder>" env -u ANTHROPIC_API_KEY -u ANTHROPIC_AUTH_TOKEN '
    "-u CLAUDE_CODE_OAUTH_TOKEN claude auth login"
}
