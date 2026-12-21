"""Standard synchronous pricing. https://platform.claude.com/docs/en/models/haiku-5-5/overview"""

import os


def estimate(provider, usage):
    if provider in ("mock", "manual"):
        return {"usd": 0, "vnd": 0}
    base = os.getenv("LLM_BASE_URL", "").rstrip("/")
    if (
        provider != "openai"
        or base != "https://api.anthropic.com/v1"
        or os.getenv("LLM_MODEL") != "claude-haiku-5-5"
    ):
        return None
    prompt = usage.get("prompt_tokens")
    output = usage.get("completion_tokens")
    cached = usage.get("cached_tokens", 0)
    if prompt is None or output is None or not 0 <= cached <= prompt or output < 0:
        return None
    # Integer units of 10^-8 USD per token. Cache writes are not requested.
    factor = 5 if prompt > 100_000 else 1
    incoming = ((prompt - cached) * 10 + cached) * factor
    outgoing = output * 50 * factor
    usd = (incoming + outgoing) / 100_000_000
    try:
        rate = int(os.getenv("USD_VND", "26000"))
        if not 0 < rate < 1_000_000:
            raise ValueError
    except ValueError:
        rate = 26000
    return dict(
        model="claude-haiku-5-5",
        usd=usd,
        input_usd=incoming / 100_000_000,
        output_usd=outgoing / 100_000_000,
        vnd=round(usd * rate, 2),
        rate=rate,
    )
