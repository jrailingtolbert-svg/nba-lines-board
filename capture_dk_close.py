"""Targeted pretip totals poll, without a full PULSE site rebuild or paid feed."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from build_site import add_public_lines, http, read, write
from dk_capture import CLOSE_WINDOW, finalized
from pregame_guard import BUFFER, dt
from sources import ESPN, ET, game_state


def collect(state, *, clock=lambda: datetime.now(timezone.utc), scoreboard=http, relay=add_public_lines):
    local = clock().astimezone(ET)
    today = local.strftime("%Y%m%d")
    schedule = game_state(json.loads(scoreboard(ESPN+"?dates="+today))["events"])
    path = state/"dk_total_capture.json"
    archive = read(path,{})
    current = clock()
    targets = {e:g for e,g in schedule.items() if g["start"] and g["state"]=="pre" and not g["cancelled"]
               and BUFFER < dt(g["start"])-current <= BUFFER+CLOSE_WINDOW}
    if targets:
        with TemporaryDirectory() as td:
            # Only the dedicated totals archive is persisted by this job.
            relay(Path(td),targets,current,archive,clock)
    # Finalize only today's games in this light job; the full board handles the rest.
    merged = {**archive,**finalized({e:v for e,v in archive.items() if e in schedule},schedule,clock())}
    if merged != read(path,{}):
        write(path,merged)
    return len(targets)


if __name__ == "__main__":
    print(f"Targeted pretip teams: {collect(Path('state'))} games")
