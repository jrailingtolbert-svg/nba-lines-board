"""Season-wide chronological simulator diagnostic; does not edit the live forecast snapshot."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
import json, multiprocessing
from pathlib import Path
import numpy as np
from engine import read_pbp, fit, game, summarize_sample, actual_aggregate, tendencies

RATES=None
def replay_job(payload):
    g, draws, seed, proe=payload
    return g['id'], game(RATES,g,[],draws,seed,proe,keep_players=False)

def main():
    global RATES
    a=argparse.ArgumentParser()
    a.add_argument('--cache',type=Path,default=Path('../model/cache'))
    a.add_argument('--replay',type=Path,default=Path('../model/replay.json'))
    a.add_argument('--settings',type=Path,default=Path('forecasts.json'))
    a.add_argument('--out',type=Path,default=Path('holdout_2024_2025.json'))
    a.add_argument('--draws',type=int,default=10000)
    a.add_argument('--workers',type=int,default=6)
    p=a.parse_args()
    source=json.loads(p.settings.read_text()); calibration=source['validation']['training_calibration']
    years=source['validation']['training_seasons']
    RATES=fit(read_pbp(p.cache,years))
    RATES.update(pace=calibration['pace_runoff_seconds'],cal_gain=calibration['gain_adjustment'])
    gh=json.loads(p.replay.read_text())['games']
    gh=sorted(gh,key=lambda g:g['kickoff_utc'])
    season=sorted({g['season'] for g in gh})
    if min(season)<=max(years):raise ValueError('overlapping train and validation sets')
    hold=read_pbp(p.cache,season)
    actual=actual_aggregate(hold,{g['id'] for g in gh})
    actuals={k:v for k,v in actual.items()}
    by_yr={y:hold[hold.game_id.str.startswith(str(y)+'_')] for y in season}
    by_week={(y,w):tendencies(by_yr[y],y,w,{g[k] for g in gh if g['season']==y for k in ('home','away')})
       for y,w in {(g['season'],g['week']) for g in gh}}
    jobs=[(g,p.draws,92361+i,by_week[g['season'],g['week']]) for i,g in enumerate(gh)]
    result={}
    with ProcessPoolExecutor(max_workers=p.workers, mp_context=multiprocessing.get_context('fork')) as pool:
        for i,(k,x) in enumerate(pool.map(replay_job,jobs,chunksize=2),1):
            result[k]=x
            if i%40==0:print(f'{i}/{len(jobs)}',flush=True)
    if set(result)!=set(actuals):raise ValueError('Missing correctly paired games')
    summary=summarize_sample(result,actuals)
    pred=[]; final=[]
    for k,a in actuals.items():
        r=result[k]
        if a['margin']==0:continue
        pred.append(r['p_home']/(r['p_home']+r['p_away']))
        final.append(float(a['margin']>0))
    pred=np.array(pred);final=np.array(final); safe=np.clip(pred,1e-6,1-1e-6)
    summary.update(win_brier=float(np.mean((pred-final)**2)), win_log_loss=float(np.mean(-final*np.log(safe)-(1-final)*np.log(1-safe))),
       binary_decisions=len(pred), avg_simulated_margin_sd=float(np.mean([x['margin_sd'] for x in result.values()])),
       avg_simulated_total_sd=float(np.mean([x['total_sd'] for x in result.values()])))
    data=dict(version=source['version'], generated_at_utc=datetime.now(timezone.utc).isoformat(),draws_per_game=p.draws,
         training_seasons=years,holdout_seasons=season,validation=summary,sharp_close_benchmark_available=False,
         notes=['Pregame power inputs are from the separate ridge replay with no market inputs.',
            'Game-level simulator replay; player props and separate exact sharp-market benchmarks are not graded here.',
            'NFL regular season only. Paired comparisons are based on nflverse observed game aggregates.'])
    p.out.write_text(json.dumps(data,separators=(',',':'),allow_nan=False)+'\n')
    print(json.dumps({k:v for k,v in summary.items() if k!='game_ids'}),flush=True)
if __name__=='__main__':main()
