"""Official NBA availability data, grouped by the report's exact game date/matchup."""
from datetime import datetime, timedelta, timezone
import re
import subprocess
from urllib.request import Request, urlopen

from sources import ET, canon, row_id, team

INDEX = "https://www.nba.com/players/injury-report"
PDF = "https://ak-static.cms.nba.com/referee/injury/"
URL_RE = re.compile(r"https://ak-static\.cms\.nba\.com/referee/injury/Injury-Report_(\d{4}-\d{2}-\d{2})_(\d{2})_(\d{2})(AM|PM)\.pdf")
HEADER = re.compile(r"Injury Report:\s*(\d{2}/\d{2}/\d{2})\s+(\d{2}:\d{2}\s+[AP]M)")
GAME_DATE = re.compile(r"\d{2}/\d{2}/\d{4}")
MATCHUP = re.compile(r"([A-Z]{2,4})\s*@\s*([A-Z]{2,4})")
PLAYER_STATUS = {"Out", "Doubtful", "Questionable", "Probable", "Available"}
TEAM_STATE = {"NOT YET SUBMITTED": "not_submitted", "NO INJURIES TO REPORT": "confirmed_clear",
              "NO INJURIES REPORTED": "confirmed_clear"}
MAX_AGE = timedelta(hours=2)


def download(url):
    req = Request(url, headers={"User-Agent": "NBA Research Board/1.0"})
    with urlopen(req, timeout=10) as response:
        return response.read(12 * 1024 * 1024)


def report_instant(text):
    match = HEADER.search(text)
    if not match:
        raise ValueError("Missing official report timestamp")
    return datetime.strptime(f"{match[1]} {match[2]}", "%m/%d/%y %I:%M %p").replace(tzinfo=ET)


def parse_report(text):
    """Parse pdftotext -layout output, including table groups continued onto new pages."""
    published = report_instant(text)
    day = game = current_team = last = None
    pending_reason = ""
    games = {}
    for line in text.replace("\f", "\n").splitlines():
        line = line.strip()
        if not line or line.startswith(("Page ", "Injury Report:", "Game Date")):
            continue
        # PDF uses large horizontal gaps between semantic columns. Offsets vary by page.
        cells = re.split(r"\s{2,}", line)
        if GAME_DATE.fullmatch(cells[0]):
            day = datetime.strptime(cells.pop(0), "%m/%d/%Y").date().isoformat()
            game = current_team = last = None
        if cells and re.fullmatch(r"\d{2}:\d{2}\s*\(ET\)", cells[0]):
            cells.pop(0)
        if cells and day and (m := MATCHUP.fullmatch(cells[0])):
            game = row_id(day, canon(m[2]), canon(m[1]))
            games.setdefault(game, {})
            cells.pop(0)
            current_team = last = None
        if len(cells) == 1 and cells[0].startswith(("Injury/Illness - ", "G League - ")):
            pending_reason = cells[0]
            continue
        if not game or not cells:
            continue
        if (c := team(cells[0])) and "," not in cells[0]:
            current_team = c if c in game.split(":", 1)[-1].split("@") else None
            last = None
            cells.pop(0)
        if not current_team or not cells:
            continue
        if (mark := next((TEAM_STATE[x.upper()] for x in cells if x.upper() in TEAM_STATE), None)):
            games[game][current_team] = {"status": mark, "players": []}
            pending_reason = ""
            continue
        si = next((i for i, x in enumerate(cells) if x in PLAYER_STATUS), -1)
        if si >= 1 and "," in cells[si - 1]:
            family, given = cells[si - 1].split(",", 1)
            natural = f"{given.strip()} {family.strip()}"
            reason = " ".join(cells[si + 1:]) or pending_reason
            pending_reason = ""
            rows = games[game].setdefault(current_team, {"status": "submitted", "players": []})
            rows["status"] = "submitted"
            last = {"player": natural, "status": cells[si], "reason": reason}
            rows["players"].append(last)
            continue
        if len(cells) == 1 and last and last["reason"] and not pending_reason:
            # Trailing line from a wrapped reason. Ignore unfamiliar structural text.
            if len(cells[0]) <= 48 and not cells[0].upper().startswith(("INJURY", "STATUS", "NBA", "REPORT")):
                last["reason"] += " " + cells[0]
    games = {key: teams for key, teams in games.items() if teams}
    if not games:
        raise ValueError("No matchup/team records in NBA injury PDF")
    return published, games


def _pdf_text(body):
    if not body.startswith(b"%PDF"):
        raise ValueError("Response is not a PDF")
    p = subprocess.run(["pdftotext", "-layout", "-", "-"], input=body, capture_output=True, check=True, timeout=12)
    return p.stdout.decode("utf-8")


def fetch_injury_report(now, loader=download, pdf_text=_pdf_text):
    """Return the newest verifiable report from the current Eastern calendar day."""
    if now.tzinfo is None:
        raise ValueError("A timezone-aware as-of time is required")
    now = now.astimezone(timezone.utc)
    eastern_day = now.astimezone(ET).date()
    fallback = {"source": None, "published_at": None, "checked_at": now.isoformat(),
                "status": "unavailable", "freshness": "unavailable", "games": {}, "unavailable_reason": None}
    try:
        index = loader(INDEX + "?hidenav=true").decode("utf-8")
        candidates = {}
        for item in URL_RE.finditer(index):
            when = datetime.strptime(f"{item[1]} {item[2]}:{item[3]} {item[4]}", "%Y-%m-%d %I:%M %p").replace(tzinfo=ET)
            if when.date() == eastern_day and when <= now:
                candidates[when] = item[0]
        if not candidates:
            fallback["unavailable_reason"] = "No current-day NBA bulletins were discoverable."
            return fallback
        for when, url in sorted(candidates.items(), reverse=True)[:4]:
            try:
                date, games = parse_report(pdf_text(loader(url)))
                if date == when:
                    return {"source": url, "published_at": date.astimezone(timezone.utc).isoformat(),
                            "checked_at": now.isoformat(), "status": "available",
                            "freshness": "fresh" if now - date <= MAX_AGE else "stale", "games": games}
            except (ValueError, OSError, subprocess.SubprocessError):
                continue
        fallback["unavailable_reason"] = "Recent NBA bulletins could not be validated."
    except (ValueError, OSError):
        fallback["unavailable_reason"] = "The official NBA injury index could not be read."
    return fallback


def injuries_for_game(report, key, away, home):
    rows = report.get("games", {}).get(key, {})
    return {**{k: report.get(k) for k in ("source", "published_at", "checked_at", "status", "freshness",
                                       "unavailable_reason")},
            "teams": {canon(t): rows.get(canon(t), {"status": "not_listed", "players": []}) for t in (away, home)}}
