"""Collect independent, read-only pre-tip research snapshots, not pick inputs."""
import argparse
import json
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import sleep

from build_site import MOON, github_json, http, parse_props, read
from near_close_sources import POLL_WINDOW, capture_event, match_relay, trusted_tip
from sources import ESPN, ET, game_state

WINDOW_START = timedelta(minutes=3)
WINDOW_END = timedelta(minutes=2)
OBSERVE_OFFSET = timedelta(minutes=2, seconds=55)
PROP_PATH = r"/props/nba/[a-z0-9-]+/"
UTC = timezone.utc


def now_utc():
    return datetime.now(UTC)


def scoreboard(now):
    dates = now.astimezone(ET).strftime("%Y%m%d")
    later = (now + timedelta(hours=1)).astimezone(ET).strftime("%Y%m%d")
    if dates != later:
        dates += "-" + later
    return game_state(json.loads(http(ESPN + "?dates=" + dates))["events"])


def relay():
    return github_json("kevbowl/odds-fetcher", "odds/nba.json")


def observed(get, clock):
    try:
        value = get()
    except Exception as exc:
        print(f"Source unavailable: {type(exc).__name__}", flush=True)
        value = None
    return value, clock()


def discover_props(state, candidates):
    prior = read(state / "dk_props.json", {})
    paths = {}
    for event in candidates:
        src = prior.get(event, {}).get("source", "")
        if isinstance(src, str) and re.fullmatch(re.escape(MOON) + PROP_PATH, src):
            paths[event] = [src]
    if len(paths) == len(candidates):
        return paths
    html = http(MOON + "/nba/")
    published = {MOON + p for p in re.findall(r'href="(' + PROP_PATH + ')"', html)}
    missing = set(candidates) - set(paths)
    # Resolve unknown URLs from the publisher outside the strict capture window.
    def identity(url):
        try:
            event, _ = parse_props(http(url), url, now_utc())
            return event, url
        except Exception:
            return None, url
    with ThreadPoolExecutor(max_workers=8) as pool:
        for event, url in pool.map(identity, sorted(published)[:30]):
            if event in missing:
                paths.setdefault(event, []).append(url)
    return paths


def choose_targets(schedule, relay_data, now, watch, existing, known_props=None):
    matched = match_relay(schedule, relay_data) if relay_data is not None else {}
    out = defaultdict(list)
    for event, game in schedule.items():
        if existing(event):
            continue
        tip = trusted_tip(event, game, matched.get(event),
                          {**(known_props or {}).get(event, {}), "event": event})
        if tip and tip - WINDOW_END > now and tip - OBSERVE_OFFSET <= now + watch:
            out[tip].append(event)
    return out


def _path(state, event):
    if not re.fullmatch(r"\d{4}-\d\d-\d\d:[A-Z]{3}@[A-Z]{3}", event):
        raise ValueError("Invalid event key")
    day, match = event.split(":")
    return state / "near_close" / day / (match + ".json")


def collect(state, watch, *, clock=now_utc, pause=sleep, fetch_score=scoreboard,
            fetch_relay=relay, prop_paths=discover_props, fetch_prop=http, dry_run=False,
            poll_window=False, archived_paths=()):
    archived = set(archived_paths)
    def exists(event):
        path = _path(state, event)
        return path.exists() or path.relative_to(state).as_posix() in archived

    started = clock()
    schedule = fetch_score(started)
    if not choose_targets(schedule, None, started, watch + timedelta(minutes=20),
                          exists):
        print("No upcoming eligible games", flush=True)
        return 0
    seed, _ = observed(fetch_relay, clock)
    current = clock()
    targets = choose_targets(schedule, seed, current, watch, exists,
                             read(state / "dk_props.json", {}))
    print("Planned window groups:", sorted((t.isoformat(), sorted(e)) for t, e in targets.items()),
          flush=True)
    if dry_run or not targets:
        return 0
    urls, _ = observed(lambda: prop_paths(state, [e for es in targets.values() for e in es]), clock)
    urls = urls or {}
    captured = set()
    window_start = POLL_WINDOW if poll_window else WINDOW_START
    for planned, keys in sorted(targets.items()):
        staged = {}
        # Groups are fetched together so simultaneous tips share one scoreboard and relay poll.
        # A delayed runner already in the wide window fetches immediately.
        # Save the latest valid observation for each market; retry close to T–3.
        offsets = ((min(POLL_WINDOW, planned - clock()), OBSERVE_OFFSET,
                    timedelta(minutes=2, seconds=26)) if poll_window
                   else (OBSERVE_OFFSET, timedelta(minutes=2, seconds=26)))
        for idx, offset in enumerate(offsets):
            if poll_window and idx == 0 and offset <= OBSERVE_OFFSET:
                continue  # The normal first poll already runs immediately.
            pending = [e for e in keys if not exists(e)
                       and (poll_window or not (staged.get(e, {}).get("draftkings_props") and
                               len(staged[e]["game_markets"].get("draftkings", [])) == 3))]
            if not pending:
                break
            remaining = ((planned - offset) - clock()).total_seconds()
            if remaining > 0:
                pause(remaining)
            if not planned - window_start <= clock() < planned - WINDOW_END:
                break
            entries = [(e, url) for e in pending for url in urls.get(e, ())[:1]]
            with ThreadPoolExecutor(max_workers=40) as p:
                sq = p.submit(observed, lambda: fetch_score(clock()), clock)
                rq = p.submit(observed, fetch_relay, clock)
                props = {e: (u, p.submit(observed, lambda u=u: fetch_prop(u), clock)) for e, u in entries}
                refreshed, schedule_seen = sq.result()
                feed, seen = rq.result()
                if refreshed is None or schedule_seen >= planned - WINDOW_END:
                    continue  # This poll didn't reverify pregame status.
                matched = match_relay(refreshed, feed) if feed is not None else {}
                for event in pending:
                    if event not in refreshed:
                        continue
                    item, prop_seen = None, None
                    if event in props:
                        url, future = props[event]
                        html, prop_seen = future.result()
                        if html is not None:
                            try:
                                key, prop = parse_props(html, url, prop_seen)
                                if key == event:
                                    item = {**prop, "event": key}
                            except (ValueError, KeyError):
                                pass
                    record = capture_event(event, refreshed[event], matched.get(event), seen,
                                           prop=item, prop_seen=prop_seen, scheduled_tip=planned,
                                           window_start=window_start)
                    if not record or not (record.get("game_markets") or record.get("draftkings_props")):
                        continue
                    previous = staged.get(event)
                    if previous and previous["listed_tip_utc"] == record["listed_tip_utc"]:
                        merged = {}
                        for source in (previous, record):
                            for book, rows in source["game_markets"].items():
                                book_rows = merged.setdefault(book, {})
                                book_rows.update((row["market"], row) for row in rows)
                        record["game_markets"] = {bk: list(rows.values()) for bk, rows in merged.items()}
                        for key in ("draftkings_props", "prop_tip_utc", "game_observed_at_utc"):
                            record[key] = record[key] or previous[key]
                    staged[event] = record
        for event, record in staged.items():
            if poll_window:
                tip = datetime.fromisoformat(record["listed_tip_utc"])
                start = tip - WINDOW_START
                stamps = [r["observed_at_utc"] for rs in record["game_markets"].values() for r in rs]
                if record["draftkings_props"]:
                    stamps.append(record["draftkings_props"]["observed_at_utc"])
                record["capture_window"] = ("T3_T2" if all(datetime.fromisoformat(s) >= start for s in stamps)
                                            else "T15_T2_poll")
            path = _path(state, event)
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                with path.open("x") as out:
                    out.write(json.dumps(record, sort_keys=True, ensure_ascii=False,
                                         allow_nan=False, separators=(",", ":")) + "\n")
            except FileExistsError:
                continue
            captured.add(event)
            print("Archived", event, flush=True)
        for event in keys:
            if event not in captured and not exists(event):
                print("No eligible pregame observation:", event, flush=True)
    return len(captured)


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--state", default=Path("state"), type=Path)
    a.add_argument("--watch-minutes", default=22, type=int, choices=range(1, 37))
    a.add_argument("--dry-run", action="store_true")
    a.add_argument("--poll-window", action="store_true")
    a.add_argument("--archive-manifest", type=Path)
    args = a.parse_args()
    archived = (args.archive_manifest.read_text().splitlines()
                if args.archive_manifest else ())
    collect(args.state, timedelta(minutes=args.watch_minutes), dry_run=args.dry_run,
            poll_window=args.poll_window, archived_paths=archived)
