"""Lossless date-sharded storage for the public NBA quote history.

The legacy path remains a readable JSON object; after migration it is empty.
The original blob remains in Git history. A verified manifest inventories shards.
"""
from collections import Counter
from datetime import date
from pathlib import Path
import hashlib
import json
import os

MAX_BYTES = 90 * 1024 * 1024
FORMAT = "pulse-market-history-v1"

def _bytes(obj):
    return (json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode()

def _sha(raw):
    return hashlib.sha256(raw).hexdigest()

def _day(event):
    day, sep, _ = event.partition(":")
    if not sep or date.fromisoformat(day).isoformat() != day:
        raise ValueError(f"Invalid market history event: {event!r}")
    return day

def _atomic(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(raw)
    os.replace(tmp, path)

def _legacy(state):
    p = state / "market_history.json"
    return p.read_bytes() if p.exists() else b"{}"

def _manifest(state):
    p = state / "market_history_manifest.json"
    if not p.exists():
        return None
    manifest = json.loads(p.read_bytes())
    if manifest.get("format") != FORMAT or not isinstance(manifest.get("shards"), dict):
        raise ValueError("Invalid market-history manifest")
    return manifest

def _shards(state, manifest):
    merged = {}
    for day, info in manifest["shards"].items():
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError("Invalid shard date")
        raw = (state / "market_history" / (day + ".json")).read_bytes()
        if len(raw) != info["bytes"] or _sha(raw) != info["sha256"]:
            raise ValueError(f"Market history shard integrity error: {day}")
        part = json.loads(raw)
        if len(part) != info["events"] or sum(map(len, part.values())) != info["rows"]:
            raise ValueError(f"Market history shard count error: {day}")
        for event, rows in part.items():
            if _day(event) != day or event in merged or not isinstance(rows, list):
                raise ValueError(f"Invalid shard event: {event}")
            merged[event] = rows
    return merged

def read_history(state):
    state = Path(state)
    legacy = json.loads(_legacy(state))
    manifest = _manifest(state)
    if manifest is None:
        return legacy
    merged = _shards(state, manifest)
    # A completed migration may still have the old file if interrupted before
    # clearing it. Preserve it only if every old row is already represented.
    _preserved(legacy, merged)
    return merged

def _preserved(old, new):
    for event, old_rows in old.items():
        new_rows = new.get(event)
        if new_rows is None:
            raise ValueError(f"Refusing to drop market history event {event}")
        if old_rows != new_rows:
            if Counter(map(_bytes, old_rows)) - Counter(map(_bytes, new_rows)):
                raise ValueError(f"Refusing to drop market history rows for {event}")

def write_history(state, history):
    state = Path(state)
    old_manifest = _manifest(state)
    old_raw = _legacy(state)
    previous = read_history(state)
    _preserved(previous, history)
    by_day = {}
    for event, rows in history.items():
        if not isinstance(rows, list):
            raise ValueError("Expected list of quote rows")
        by_day.setdefault(_day(event), {})[event] = rows
    # Validate every prospective shard before modifying any existing file.
    payloads, inventory = {}, {}
    for day, group in sorted(by_day.items()):
        raw = _bytes(group)
        if len(raw) >= MAX_BYTES:
            raise ValueError(f"Market history shard {day} exceeds safe GitHub size")
        payloads[day] = raw
        inventory[day] = dict(bytes=len(raw), sha256=_sha(raw), events=len(group),
                              rows=sum(map(len, group.values())))
    migration = (old_manifest["legacy_migration"] if old_manifest is not None else
                 dict(sha256=_sha(old_raw), bytes=len(old_raw), events=len(previous),
                      rows=sum(map(len, previous.values()))))
    manifest = dict(format=FORMAT, legacy_migration=migration, shards=inventory)
    for day, raw in payloads.items():
        info = old_manifest["shards"].get(day) if old_manifest else None
        path = state / "market_history" / (day + ".json")
        if info != inventory[day]:
            _atomic(path, raw)
    # Verify the exact full reconstructed dictionary before clearing legacy.
    if _shards(state, manifest) != history:
        raise ValueError("Market history migration parity failed")
    _atomic(state / "market_history_manifest.json", _bytes(manifest))
    if json.loads(old_raw):
        _atomic(state / "market_history.json", b"{}\n")
        print(f"Market history migration verified: {migration['events']} legacy events, "
              f"{migration['rows']} legacy rows, SHA256 {migration['sha256']}")
    print(f"Market history parity: {len(history)} events, {sum(map(len, history.values()))} "
          f"rows, {len(inventory)} daily shards, max {max((x['bytes'] for x in inventory.values()), default=0)} bytes")
