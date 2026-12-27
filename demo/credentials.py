"""Read the analyst key on the server. Never send it to the browser."""

import os
import shlex
from pathlib import Path


def api_key():
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if key:
        return key
    path = os.getenv("ESI_OPENAI_ENV_FILE")
    if path:
        try:
            for line in Path(path).expanduser().read_text().splitlines():
                name, sep, value = line.strip().removeprefix("export ").partition("=")
                if sep and name.strip() == "OPENAI_API_KEY":
                    values = shlex.split(value, comments=True)
                    return values[0] if len(values) == 1 else None
        except (OSError, ValueError):
            return None
    return None
