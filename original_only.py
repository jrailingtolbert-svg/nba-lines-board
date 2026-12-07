"""Public PULSE allowlists. Forecast experiments remain outside the public board."""
CHALLENGER = "Challenger v0.1"
PAPER_RULES = frozenset(("Challenger v0.1 / paper spread rules v1",
                        "Challenger v0.1 / open paper v2"))
SIMULATION = "Market Scenario Simulator v1"
SIM_FIELDS = ("version", "draws", "score", "game_lines", "player_props",
              "injuries", "calculated_at", "player_history", "box_score")
SIM_NOTES = [
    "Game scores are anchored to observed market lines (with vig removed), not independently estimated.",
    "Props use recent box scores where available; otherwise two-sided DraftKings quotes may provide a market-only reference.",
    "Prop estimates are conditional on playing; reported Out players are not priced.",
]


def challenger_report(value):
    games = [x for x in value.get("games", []) if x.get("model") == CHALLENGER]
    paper = [x for x in value.get("paper", []) if x.get("model") in PAPER_RULES and x.get("real_wager") is False]
    return {k:v for k,v in (("games",games),("paper",paper)) if v}


def original_simulation(value):
    if value.get("version") != SIMULATION:
        return None
    return {**{k:value[k] for k in SIM_FIELDS if k in value}, "notes":SIM_NOTES}


def slate(value):
    return {g:filtered for g,x in value.items() if (filtered:=original_simulation(x))}
