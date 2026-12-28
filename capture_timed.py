"""Kickoff-aligned observation targets, plus unchanged broad legacy pre-tip lane.

T60/T15 labels identify the requested target, not an exact quote time. A
completed retrieval must fit its explicit window, and every capture is before
the earliest listed tip minus two minutes. No model or pick inputs are written.
"""
import argparse
import copy
import json
import re
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from time import sleep

from capture_near_close import (now_utc, scoreboard, relay, observed, discover_props,
                               _path, OBSERVE_OFFSET, WINDOW_END)
from build_site import http, parse_props, read
from near_close_sources import capture_event, match_relay, trusted_tip, POLL_WINDOW, T3
from pregame_guard import dt
from sources import ET,row_id

SLOTS = {"T60": (timedelta(minutes=60), timedelta(minutes=55)),
         "T15": (timedelta(minutes=15), timedelta(minutes=10)),
         "T3": (timedelta(minutes=3), timedelta(minutes=2))}
RETRY = timedelta(seconds=29)
START_DELAY = timedelta(seconds=5)


def slot_path(state, event, slot, miss=False):
    p = _path(state, event)
    return p.with_name(p.stem + "-" + slot + (".missed.json" if miss else ".json"))


def schedule_actions(state, schedule, relay_data, now, watch, archived, known_props):
    matched = match_relay(schedule, relay_data) if relay_data is not None else {}
    actions, misses = defaultdict(list), []
    horizon = now + watch
    def exists(path):
        return path.exists() or path.relative_to(state).as_posix() in archived
    for event, game in schedule.items():
        tip = trusted_tip(event, game, matched.get(event), {**known_props.get(event, {}), "event": event})
        if not tip or now >= tip - WINDOW_END:
            # After a game starts, a missing artifact is only a retrospective
            # status notice, never a backfilled observation. Keep it bounded to
            # the current ET slate and give a successful artifact precedence.
            try:
                start=dt(game.get("start"))
                current=(start.astimezone(ET).date()==now.astimezone(ET).date()
                         and row_id(start.astimezone(ET).date().isoformat(),game["home"],game["away"])==event
                         and timedelta(0)<=now-start<=timedelta(hours=6))
            except (ValueError,TypeError,KeyError,AttributeError):current=False
            if current and not game.get("cancelled"):
                for slot in SLOTS:
                    if not exists(slot_path(state,event,slot)) and not exists(slot_path(state,event,slot,True)):
                        misses.append((event,start,slot,"NO_CAPTURE_RECORDED_AFTER_TIP"))
            continue
        for slot, (start, end) in SLOTS.items():
            path = slot_path(state, event, slot)
            if exists(path):
                continue
            opening, closing = tip-start, tip-end
            if now >= closing:
                if not exists(slot_path(state, event, slot, True)):
                    misses.append((event, tip, slot, "runner_arrived_after_window"))
                continue
            first = max(now, opening+START_DELAY)
            if first <= horizon:
                actions[first].append((event, tip, slot))
                retry = max(first+RETRY, opening+START_DELAY+RETRY)
                if retry < closing:
                    actions[retry].append((event, tip, slot))
        # Preserve legacy broad-window poll and two late attempts, independently
        # of whether the separate timed milestone files have already been saved.
        if not exists(_path(state,event)) and tip-OBSERVE_OFFSET <= horizon:
            first = max(now,tip-POLL_WINDOW+START_DELAY)
            if first < tip-OBSERVE_OFFSET:
                actions[first].append((event,tip,"legacy"))
            for at in (tip-OBSERVE_OFFSET,tip-timedelta(minutes=2,seconds=26)):
                if now <= at < tip-WINDOW_END:
                    actions[at].append((event,tip,"legacy"))
            if tip-OBSERVE_OFFSET < now < tip-WINDOW_END:
                actions[now].append((event,tip,"legacy"))
    return actions,misses


def merge_legacy(previous,record):
    if previous and previous["listed_tip_utc"]==record["listed_tip_utc"]:
        merged={}
        for source in (previous,record):
            for book,rows in source["game_markets"].items():
                by_market=merged.setdefault(book,{})
                by_market.update((row["market"],row) for row in rows)
        record["game_markets"]={book:list(rows.values()) for book,rows in merged.items()}
        for key in ("draftkings_props","prop_tip_utc","game_observed_at_utc"):
            record[key]=record[key] or previous[key]
    return record


def timed_record(record,slot,schedule_seen):
    start,end=SLOTS[slot]
    tip=datetime.fromisoformat(record["listed_tip_utc"])
    if not tip-start <= schedule_seen < tip-end:
        return None
    # Only fully paired quotes enter this research lane. Never join separate offers.
    data=record["draftkings_props"]
    if data:
        rows=[r for r in data["rows"] if r.get("is_two_way") is True and set(r["prices"])=={"O","U"}]
        data=dict(data,rows=rows) if rows else None
    record["game_markets"]={k:v for k,v in record["game_markets"].items() if k=="draftkings"}
    record["draftkings_props"]=data
    record["milestone"]=slot
    record["target_utc"]=(tip-start).isoformat()
    record["window_closes_utc"]=(tip-end).isoformat()
    record["schedule_observed_at_utc"]=schedule_seen.isoformat()
    record["prop_minutes_before_tip"]=round((tip-datetime.fromisoformat(data["observed_at_utc"])).total_seconds()/60,4) if data else None
    record["game_minutes_before_tip"]=round((tip-datetime.fromisoformat(record["game_observed_at_utc"])).total_seconds()/60,4) if record.get("game_observed_at_utc") else None
    record["props_status"]="paired_observation" if data else "missing_paired_props"
    record["status"]="captured" if record["game_markets"] or data else "no_eligible_quotes"
    return record


def collect_timed(state,watch,*,clock=now_utc,pause=sleep,fetch_score=scoreboard,fetch_relay=relay,
                  prop_paths=discover_props,fetch_prop=http,dry_run=False,archived_paths=(),publish=None):
    state=Path(state);archived=set(archived_paths)
    def exists(path):return path.exists() or path.relative_to(state).as_posix() in archived
    def save(path,row):
        path.parent.mkdir(parents=True,exist_ok=True)
        try:
            with path.open("x") as f:f.write(json.dumps(row,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(",",":"))+"\n")
        except FileExistsError:return False
        return True
    attempts=defaultdict(list)
    def miss(event,tip,slot,why):
        path=slot_path(state,event,slot,True)
        if exists(slot_path(state,event,slot)) or exists(path):return []
        if save(path,dict(event=event,milestone=slot,status="missed_target",reason=why,
                          listed_tip_utc=tip.isoformat(),target_utc=(tip-SLOTS[slot][0]).isoformat(),
                          window_closes_utc=(tip-SLOTS[slot][1]).isoformat(),
                          checked_at_utc=clock().isoformat(),official_close=False,
                          attempts=attempts.get((event,tip,slot),[]))):
            print("Missed target",event,slot,why,flush=True);return [path]
        return []
    started=clock()
    schedule=fetch_score(started)
    known=read(state/"dk_props.json",{})
    prelim,overdue=schedule_actions(state,schedule,None,started,watch+timedelta(minutes=20),archived,known)
    if not prelim:
        if not dry_run:
            paths=[p for e,t,s,r in overdue for p in miss(e,t,s,r)]
            if publish and paths:publish(paths)
        return 0
    seed,_=observed(fetch_relay,clock)
    actions,overdue=schedule_actions(state,schedule,seed,clock(),watch,archived,known)
    print("Planned timed groups:",[(at.isoformat(),[(e,s) for e,t,s in items]) for at,items in sorted(actions.items())],flush=True)
    if dry_run:return 0
    paths=[p for e,t,s,r in overdue for p in miss(e,t,s,r)]
    if publish and paths:publish(paths)
    urls,_=observed(lambda:prop_paths(state,sorted({e for items in actions.values() for e,t,s in items})),clock)
    urls=urls or {};staged={};partial={};last_times={}
    for at,items in sorted(actions.items()):
        for e,t,s in items:last_times[e,t,s]=at
    count=0
    for at,items in sorted(actions.items()):
        remaining=(at-clock()).total_seconds()
        if remaining>0:pause(remaining)
        due=[]
        for e,tip,s in items:
            path=_path(state,e) if s=="legacy" else slot_path(state,e,s)
            win=(POLL_WINDOW,WINDOW_END) if s=="legacy" else SLOTS[s]
            if not exists(path) and tip-win[0]<=clock()<tip-win[1]:
                due.append((e,tip,s))
        # Same target groups share the fetch, including legacy/T15/T3.
        refreshed=feed=None;seen=schedule_seen=clock();matched={};parsed={};prop_attempt={}
        if due:
            events=sorted({e for e,t,s in due})
            with ThreadPoolExecutor(max_workers=40) as pool:
                sq=pool.submit(observed,lambda:fetch_score(clock()),clock)
                rq=pool.submit(observed,fetch_relay,clock)
                ps={e:(urls[e][0],pool.submit(observed,lambda u=urls[e][0]:fetch_prop(u),clock))
                    for e in events if urls.get(e)}
                refreshed,schedule_seen=sq.result();feed,seen=rq.result()
                matched=match_relay(refreshed,feed) if refreshed is not None and feed is not None else {}
                for e,(url,future) in ps.items():
                    html,prop_seen=future.result()
                    prop_attempt[e]=(html is not None,prop_seen)
                    if html is not None:
                        try:
                            key,p=parse_props(html,url,prop_seen)
                            if key==e:parsed[e]=({**p,"event":key},prop_seen)
                        except (ValueError,KeyError):pass
        written=[]
        for e,tip,s in due:
            start,end=(POLL_WINDOW,WINDOW_END) if s=="legacy" else SLOTS[s]
            ok,finished=prop_attempt.get(e,(False,None))
            item,prop_seen=parsed.get(e,(None,None))
            verified_tip=trusted_tip(e,refreshed.get(e),matched.get(e),item) if refreshed else None
            earliest=min(tip,verified_tip) if verified_tip else tip
            # Classify timing against earliest known source tip.
            if s!="legacy":
                reason=("LATE_SNAPSHOT" if finished and finished>=earliest-WINDOW_END else
                        "OUTSIDE_TARGET_WINDOW" if finished and finished>=earliest-end else
                        "COLLECTOR_FAILED" if refreshed is None or (e in prop_attempt and not ok) else
                        "NO_PROP_SOURCE" if e not in prop_attempt else
                        "NO_ELIGIBLE_QUOTE" if e not in parsed else "OBSERVATION_RETURNED")
                attempts[e,tip,s].append(dict(
                    prop_fetch_completed_at_utc=finished.isoformat() if finished else None,
                    game_fetch_completed_at_utc=seen.isoformat(),
                    schedule_fetch_completed_at_utc=schedule_seen.isoformat(),status=reason))
            if refreshed is None or e not in refreshed:continue
            start,end=(POLL_WINDOW,WINDOW_END) if s=="legacy" else SLOTS[s]
            if schedule_seen>=tip-end:continue
            item,prop_seen=parsed.get(e,(None,None))
            row=capture_event(e,refreshed[e],matched.get(e),seen,prop=item,prop_seen=prop_seen,
                              scheduled_tip=tip,window_start=start,window_end=end)
            if not row:continue
            if s=="legacy":
                if row.get("game_markets") or row.get("draftkings_props"):
                    staged[e,tip]=merge_legacy(staged.get((e,tip)),row)
            else:
                row=timed_record(row,s,schedule_seen)
                if row:
                    row["attempts"]=list(attempts[e,tip,s])
                    if not row["draftkings_props"]:
                        row["props_status"]=attempts[e,tip,s][-1]["status"]
                if row and row["status"]=="captured":
                    if row["draftkings_props"]:
                        path=slot_path(state,e,s)
                        if save(path,row):written.append(path);count+=1
                    else:partial[e,tip,s]=row
        for e,tip,s in items:
            if last_times[e,tip,s]!=at:continue
            if s=="legacy":
                row=staged.get((e,tip))
                if row and not exists(_path(state,e)):
                    actual_tip=datetime.fromisoformat(row["listed_tip_utc"])
                    stamps=[r["observed_at_utc"] for rs in row["game_markets"].values() for r in rs]
                    if row["draftkings_props"]:stamps.append(row["draftkings_props"]["observed_at_utc"])
                    row["capture_window"]="T3_T2" if all(datetime.fromisoformat(x)>=actual_tip-T3 for x in stamps) else "T15_T2_poll"
                    path=_path(state,e)
                    if save(path,row):written.append(path)
            elif not exists(slot_path(state,e,s)):
                row=partial.get((e,tip,s))
                if row:
                    row["attempts"]=list(attempts[e,tip,s])
                    codes=[x["status"] for x in row["attempts"]]
                    row["props_status"]=("LATE_SNAPSHOT" if "LATE_SNAPSHOT" in codes else
                                         "COLLECTOR_FAILED" if "COLLECTOR_FAILED" in codes else
                                         "NO_ELIGIBLE_QUOTE")
                    path=slot_path(state,e,s)
                    if save(path,row):written.append(path);count+=1
                else:
                    codes=[x["status"] for x in attempts[e,tip,s]]
                    reason=("LATE_SNAPSHOT" if "LATE_SNAPSHOT" in codes else
                            "COLLECTOR_FAILED" if "COLLECTOR_FAILED" in codes else
                            "NO_ELIGIBLE_QUOTE" if codes else "MISSED_TARGET_WINDOW")
                    written.extend(miss(e,tip,s,reason))
        if publish and written:publish(written)
    return count


if __name__=="__main__":
    a=argparse.ArgumentParser()
    a.add_argument("--state",default=Path("state"),type=Path)
    a.add_argument("--watch-minutes",default=22,type=int,choices=range(1,37))
    a.add_argument("--dry-run",action="store_true")
    a.add_argument("--archive-manifest",type=Path)
    a.add_argument("--publish",action="store_true")
    args=a.parse_args()
    archived=args.archive_manifest.read_text().splitlines() if args.archive_manifest else ()
    with ThreadPoolExecutor(max_workers=1) as publisher:
        futures=[]
        def publish(paths):
            if args.publish:
                futures.append(publisher.submit(subprocess.run,["bash","publish_near_close.sh",*(str(p) for p in paths)],check=True))
        collect_timed(args.state,timedelta(minutes=args.watch_minutes),dry_run=args.dry_run,
                      archived_paths=archived,publish=publish)
        for f in futures:f.result()
