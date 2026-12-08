"""Record reproducible DraftKings and Circa NFL pregame game-side observations."""
import argparse
from collections import defaultdict
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

from history.build_history import GAMES, RELAY, NAMES, load_games, relay_quotes, stamp

BUFFER=timedelta(minutes=2)
BOOKS={'draftkings','circasports'}
MARKETS={'h2h','spreads','totals'}
def utc(value):
    return value.astimezone(timezone.utc).isoformat().replace('+00:00','Z')

def exact_pairs(rows):
    groups=defaultdict(list)
    for r in rows:
        if r.get('book') in BOOKS and r.get('market') in MARKETS and r.get('phase')=='pregame':
            groups[tuple(r[k] for k in ('event_id','book','market','quote_at','observed_at'))].append(r)
    return [g for g in groups.values() if len(g)==2 and len({r['side'] for r in g})==2]

def windows(data,games):
    lookup=defaultdict(list)
    for q in data:
        try:
            a=NAMES[q['away_team'].split()[-1].casefold()]
            h=NAMES[q['home_team'].split()[-1].casefold()]
            lookup[(a,h)].append(stamp(q['commence_time']))
        except (KeyError,TypeError,ValueError,AttributeError):
            continue
    out={}
    for g in games:
        if not g['kickoff'] or g['status']!='scheduled':
            continue
        league=stamp(g['kickoff'])
        candidates=[x for x in lookup[(g['away'],g['home'])] if abs(x-league)<=timedelta(minutes=20)]
        if len(candidates)==1:
            out[g['id']]=min(league,candidates[0])
    return out

def capture(events,games,seen,raw_digest):
    cutoff=windows(events,games)
    allow=[g for g in games if g['id'] in cutoff and seen<cutoff[g['id']]-BUFFER]
    result=[]
    for pair in exact_pairs(relay_quotes(events,allow,seen)):
        event=pair[0]['event_id'];tip=cutoff[event]
        for r in pair:
            result.append({**r,'scheduled_kickoff':utc(tip),'minutes_to_scheduled_kickoff':round((tip-seen).total_seconds()/60,2),
                           'snapshot_sha256':raw_digest,'is_official_close':False})
    return result

def append_rows(path, rows):
    path.mkdir(parents=True,exist_ok=True)
    additions=defaultdict(list)
    for pair in exact_pairs(rows):
        event=pair[0]['event_id']
        group=(pair[0]['book'],pair[0]['market'],pair[0]['quote_at'],
               tuple(sorted((r['side'],str(r['line']),r['price']) for r in pair)))
        additions[event].append((group,pair))
    changed=0;added=0
    for event,items in additions.items():
        if not all(c.isalnum() or c=='_' for c in event) or len(event)>40:
            continue
        dst=path/(event+'.json')
        doc=json.loads(dst.read_text()) if dst.exists() else {'event_id':event,'quotes':[]}
        known={(g[0]['book'],g[0]['market'],g[0]['quote_at'],
                tuple(sorted((r['side'],str(r['line']),r['price']) for r in g))) for g in exact_pairs(doc['quotes'])}
        count=0
        for group,pair in items:
            if group not in known:
                doc['quotes'].extend(pair);known.add(group);count+=len(pair)
        if count:
            tmp=dst.with_suffix('.tmp')
            tmp.write_text(json.dumps(doc,separators=(',',':'),allow_nan=False)+'\n')
            tmp.replace(dst);changed+=1;added+=count
    return {'games_updated':changed,'quote_sides_added':added}

def get(url):
    with urlopen(Request(url,headers={'User-Agent':'PULSE NFL quote archive'}),timeout=22) as r:
        raw=r.read(4_000_001)
    if len(raw)>4_000_000:
        raise ValueError('over source size limit')
    return raw

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--archive',type=Path,default=Path(__file__).resolve().parent/'quote-history');ap.add_argument('--seed',type=Path)
    p=ap.parse_args()
    if p.seed:
        old=json.loads(p.seed.read_text())
        rows=[];games={g['id']:g for g in old['game_history'] if g.get('kickoff')}
        for pair in exact_pairs(old['market_quotes']):
            try:
                g=games[pair[0]['event_id']];tip=stamp(g['kickoff']);seen=stamp(pair[0]['observed_at'])
                if not stamp(pair[0]['quote_at'])<=seen<tip-(BUFFER+timedelta(minutes=20)):continue
                for r in pair:
                    rows.append({**r,'scheduled_kickoff':utc(tip),
                                 'minutes_to_scheduled_kickoff':round((tip-seen).total_seconds()/60,2),
                                 'snapshot_sha256':None,'is_official_close':False})
            except (TypeError,KeyError,ValueError):
                continue
        print(json.dumps({'seed':append_rows(p.archive,rows)}))
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as td:
        path=Path(td)/'games.csv';path.write_bytes(get(GAMES))
        games=load_games(path)
        raw=get(RELAY);seen=datetime.now(timezone.utc)
        rows=capture(json.loads(raw),games,seen,hashlib.sha256(raw).hexdigest())
    summary={'observed_at_utc':utc(seen),'eligible_matches':len({r['event_id'] for r in rows}),
             'paired_markets':len(rows)//2,**append_rows(p.archive,rows)}
    print(json.dumps(summary))

if __name__=='__main__':
    main()
