"""Model prices in dollars per million tokens (Claude API list prices, November 2026).
Check https://platform.claude.com/docs/en/about-claude/pricing before relying on them.
    # OpenAI list prices, December 2026: https://developers.openai.com/api/docs/pricing"""

PRICES = {
    #                    input   output  cache read  cache write (5 min)
    "claude-haiku-5-5":  (0.10,  0.50,   0.01,       0.125),
    "claude-sonnet-5-5": (2.00, 10.00,   0.20,       2.50),
    "claude-opus-5-5":   (4.00, 20.00,   0.20,       5.00),
    "gpt-6.2-sol":       (2.00, 10.00,   0.10,       2.50),
}


def _prices(model: str) -> tuple:
    if model in PRICES:
        return PRICES[model]
    # The API may answer with a dated name such as "gpt-6.2-sol-2026-11-20": match the longest known prefix.
    for name in sorted(PRICES, key=len, reverse=True):
        if model.startswith(name):
            return PRICES[name]
    return PRICES["claude-sonnet-5-5"]


def cost_details(model: str, usage: dict) -> dict:
    """usage uses Langfuse's keys: input, output, cache_read_input_tokens, cache_creation_input_tokens.
    Returns the cost of each part and the total, in dollars."""
    p_in, p_out, p_read, p_write = _prices(model)
    parts = {
        "input": usage.get("input", 0) * p_in,
        "output": usage.get("output", 0) * p_out,
        "cache_read_input_tokens": usage.get("cache_read_input_tokens", 0) * p_read,
        "cache_creation_input_tokens": usage.get("cache_creation_input_tokens", 0) * p_write,
    }
    parts = {k: round(v / 1_000_000, 8) for k, v in parts.items() if v}
    parts["total"] = round(sum(parts.values()), 8)
    return parts
