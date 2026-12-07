"""Pair only prices supplied in the same sportsbook offer. Never infer the other side."""
import re


def parse_american(value):
    if isinstance(value, str):
        value = value.strip().replace("−", "-")
        if not re.fullmatch(r"[+-]?\d{3,8}", value):
            return None
        value = int(value)
    if type(value) not in (int, float) or not 100 <= abs(value) <= 100000000:
        return None
    return int(value) if value == int(value) else None


def prop_quote(prices):
    source = prices if isinstance(prices, dict) else {}
    offered = {side: n for side in ("O", "U") if (n := parse_american(source.get(side))) is not None}
    raw = {side: abs(n)/(abs(n)+100) if n < 0 else 100/(n+100) for side,n in offered.items()}
    paired = set(raw) == {"O","U"}
    fair = {side: v/sum(raw.values()) for side,v in raw.items()} if paired else None
    return dict(prices=offered, is_two_way=paired, raw_implied=raw, no_vig=fair)


def annotate(row):
    return {**row, **prop_quote(row.get("prices"))}


def quote_identity(row):
    """New display metadata must not create a duplicate historical snapshot."""
    return {k:v for k,v in row.items() if k not in ("raw_implied","no_vig","is_two_way")}
