"""Synthetic login probe and environment recorder; used only inside hermetic test homes."""

import json
import os
import sys
from pathlib import Path


def main() -> int:
    with Path(os.environ["FAKE_LOGIN_RECORD"]).open("a") as stream:
        stream.write(json.dumps(dict(os.environ)) + "\n")
    logged_in = os.environ.get("FAKE_LOGGED_IN") == "yes"
    if sys.argv[1:] == ["auth", "status"]:
        print(json.dumps({"loggedIn": logged_in, "configDirectory": os.environ.get("CLAUDE_CONFIG_DIR")}))
        return 0 if logged_in else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
