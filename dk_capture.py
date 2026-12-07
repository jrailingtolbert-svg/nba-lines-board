"""Capture provenance for live DraftKings research, not a pricing input."""
from datetime import timedelta, timezone
from math import isfinite
from zoneinfo import ZoneInfo

from pregame_guard import BUFFER, dt, guarded

ET = ZoneInfo("America/New_York")
CLOSE_WINDOW = timedelta(minutes=10)
CLOSE_MAX_AGE = timedelta(minutes=15)


def utc(value):
    return dt(value).astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if value is not None else None


def timestamps(observed, *, quote=None, quote_kind=None, snapshot=None):
    return dict(quote_time_utc=utc(quote), observed_at_utc=utc(observed),
                quote_time_kind=quote_kind if quote is not None else None,
                source_snapshot_at_utc=utc(snapshot))


def prop_tags(rows):
    """Only a documented standard key with a unique paired line can qualify."""
    counts = {}
    for row in rows:
        if row["variant"] == "standard":
            key = (row["player"].casefold(), row["market"])
            counts.setdefault(key, set()).add(row["line"])
    for row in rows:
        pair = set(row["prices"]) == {"O", "U"}
        key = (row["player"].casefold(), row["market"])
        alt = row["variant"] == "alternate"
        main = not alt and pair and len(counts[key]) == 1
        row.update(is_main_line=False if alt else True if main else None,
                   line_type_source="provider_market_key" if (main or alt) else "unverified")


def record_total(archive, event, row, observed, *starts):
    """Retain first clean game-day morning and latest valid pregame quote."""
    if row["book"] != "draftkings" or row["market"] != "totals" or row.get("phase") != "prematch":
        return
    quote = row.get("quote_time_utc")
    if row.get("quote_time_kind") != "provider_market_last_update":
        return  # Book-wide update is not a total timestamp.
    if not guarded(quote, observed, observed, *starts, trusted_pregame=True):
        return
    if len(row["sides"]) != 2 or {x["side"] for x in row["sides"]} != {"over", "under"}:
        return
    sides = sorted(row["sides"], key=lambda x: x["side"])
    if (sides[0]["line"] != sides[1]["line"]
        or not all(isinstance(x["line"], (int, float)) and isfinite(x["line"])
                   and 0 < x["line"] < 500 and isinstance(x["american"], (int, float))
                   and isfinite(x["american"]) and abs(x["american"]) >= 100 for x in sides)):
        return
    tip = min(map(dt, starts))
    cutoff = tip - BUFFER
    observed = dt(observed)
    local = observed.astimezone(ET)
    base = dict(book="draftkings", market="totals", phase="prematch", is_main_line=True,
                line=sides[0]["line"], sides=sides, source=row["source"],
                **timestamps(observed, quote=quote, quote_kind=row["quote_time_kind"]),
                start_utc=utc(tip), cutoff_utc=utc(cutoff),
                minutes_before_tip=round((tip-observed).total_seconds()/60, 4),
                quote_age_seconds=round((observed-dt(quote)).total_seconds(), 3))
    entry = archive.setdefault(event, {})
    if (local.date().isoformat() == event.split(":", 1)[0] and 6 <= local.hour < 12
            and "first_morning" not in entry):
        entry["first_morning"] = dict(base, role="first_observed_morning",
                                      is_opener=False, is_closer=False)
    # Keep the best safe sample even when the poll missed the near-close window.
    old = entry.get("last_pregame")
    if not old or observed > dt(old["observed_at_utc"]):
        entry["last_pregame"] = dict(base, role="last_observed_pregame",
                                     is_opener=False, is_closer=False)
    old = entry.get("near_close")
    if (cutoff-observed <= CLOSE_WINDOW and observed-dt(quote) <= CLOSE_MAX_AGE
            and (not old or observed > dt(old["observed_at_utc"]))):
        entry["near_close"] = dict(base, role="near_close_proxy", is_opener=False,
                                   is_closer=False)


def finalized(archive, schedule, now):
    """Mark valid proxy after cutoff; if a tip moved, do not qualify the old window."""
    report = {}
    for event, entry in archive.items():
        game = schedule.get(event, {})
        start = game.get("start")
        if game.get("cancelled"):
            continue
        out = dict(entry)
        proxy = entry.get("near_close")
        if proxy:
            seen = dt(proxy["observed_at_utc"])
            cutoff = min(dt(start), dt(proxy["start_utc"])) - BUFFER if start else None
            out["near_close"] = dict(proxy, is_closer=bool(
                cutoff and dt(now) >= cutoff
                and timedelta(0) < cutoff-seen <= CLOSE_WINDOW
                and timedelta(0) < dt(start)-BUFFER-seen <= CLOSE_WINDOW))
        if start and dt(now) >= dt(start)-BUFFER:
            out["near_close_status"] = ("captured" if out.get("near_close",{}).get("is_closer")
                                        else "missed")
        else:
            out.pop("near_close_status",None)
        report[event] = out
    return report
