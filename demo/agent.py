"""Web adapter for the CLI's Responses loop. Credentials stay in the server process."""

import os
import shlex
from pathlib import Path

from esi.agent import DEFAULT_MODEL, ask
from esi.enterprise.report import EnterpriseBank

CONTEXT = """This workspace reviews Meridian Global Holdings, UK (GB), as of 31 December 2025.
For questions about this group, look up the parent using its full legal name, then analyze its group.
Do not confuse it with a similarly named Irish company. Use the by_company data to compare subsidiaries.
Explain relevant direct and indirect control paths and their financial impact. Check the source IDs in the report.
For scenario questions, the limit must be an absolute USD amount. Ask for clarification on ambiguous amounts.
Use the minimum necessary calls. Do not repeat successful lookups."""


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


def model():
    return os.getenv("ESI_MODEL") or DEFAULT_MODEL


def answer(question, emit):
    from openai import OpenAI

    key = api_key()
    if not key:
        raise RuntimeError("OpenAI credential unavailable.")
    with OpenAI(
        api_key=key, base_url="https://api.openai.com/v1", timeout=75, max_retries=0
    ) as client:
        from esi.harbor.client import configured

        bank = configured(EnterpriseBank())
        try:
            return ask(
                bank,
                question,
                model(),
                client=client,
                emit=emit,
                context=CONTEXT,
            )
        finally:
            if hasattr(bank, "close"):
                bank.close()
