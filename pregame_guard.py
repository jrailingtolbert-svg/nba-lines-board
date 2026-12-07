"""Point-in-time validation for pregame quotes; live score data is separate."""
from datetime import datetime, timedelta

PRE = frozenset(("prematch", "pregame", "pre", "scheduled", "notstarted"))
BUFFER = timedelta(minutes=2)

def dt(value):
    value = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Timezone-qualified timestamp required")
    return value

def phase_ok(*records):
    """No explicit phase on a known pregame adapter is allowed; conflicting phases aren't."""
    for row in records:
        for key in ("phase", "market_phase", "quote_phase"):
            if key in row and str(row[key]).lower().replace("-", "").replace("_", "").replace(" ", "") not in PRE:
                return False
        if any(str(row.get(k, "")).casefold() in ("true","1","yes") for k in ("live","inplay","is_live","is_in_play")):
            return False
    return True

def guarded(quote, seen, forecast, *starts, trusted_pregame=False):
    """Require documented pregame context and ordered timing before the earliest tip."""
    if not trusted_pregame or not starts:
        return False
    try:
        return dt(quote) <= dt(seen) <= dt(forecast) < min(map(dt, starts)) - BUFFER
    except (ValueError, TypeError, AttributeError):
        return False
