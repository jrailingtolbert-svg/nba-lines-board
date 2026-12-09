"""NFL Snap pregame availability adapter. No fetching, market pricing, or score adjustments."""
import json,re
from urllib.parse import urlparse
from datetime import datetime,timedelta,timezone
from pathlib import Path
import numpy as np
ALPHA=.5256431671073849
BETA=.6253156720053833
GAMMA=.266194474994376
IDS=re.compile(r'^00-\d+$')
OUT={'out','inactive','ir','injured reserve','reserve injured'}
UNCERTAIN={'questionable','doubtful','dnp','did not participate'}
STARTER={'starter','confirmed starter'}
HOSTS=set('azcardinals.com atlantafalcons.com baltimoreravens.com buffalobills.com panthers.com chicagobears.com bengals.com clevelandbrowns.com dallascowboys.com denverbroncos.com detroitlions.com packers.com houstontexans.com colts.com jaguars.com chiefs.com raiders.com chargers.com therams.com miamidolphins.com vikings.com patriots.com neworleanssaints.com giants.com newyorkjets.com philadelphiaeagles.com steelers.com 49ers.com seahawks.com buccaneers.com tennesseetitans.com commanders.com'.split())
_team=lambda t:{'LAR':'LA','JAC':'JAX','WSH':'WAS'}.get(t,t)
_nm=lambda x:re.sub(r'[^a-z0-9]','',str(x).casefold())
def utc(x):
    z=datetime.fromisoformat(str(x).replace('Z','+00:00'))
    if z.tzinfo is None:raise ValueError('missing zone')
    return z.astimezone(timezone.utc)
def allowed(url):
    p=urlparse(str(url)); h=(p.hostname or '').lower().removeprefix('www.')
    return p.scheme=='https' and (h in HOSTS or h=='nfl.com' or h.endswith('.nfl.com'))
def load_file(path):
    if path is None:return {}
    d=json.loads(Path(path).read_text())
    a=d.get('games')
    if not isinstance(a,dict):raise ValueError('expected games map in injury manifest')
    return a
def roster(history,g):
    cur={}
    for team in (g['away'],g['home']):
        h=[r for r in history if _team(r['team'])==_team(team) and (r['season'],r['week'])<(g['season'],g['week'])]
        h=sorted(h,key=lambda r:(r['season'],r['week']),reverse=True)
        keys=sorted({(r['season'],r['week']) for r in h},reverse=True)[:6]
        h=[r for r in h if (r['season'],r['week']) in keys]
        pos={r['id']:r.get('position') for r in h}
        names={r['id']:r['name'] for r in h}
        lookup={}
        for i,n in names.items():lookup.setdefault(_nm(n),set()).add(i)
        pool={}
        for j,k in enumerate(keys):
            for x in [r for r in h if (r['season'],r['week'])==k]:
                pid=x['id']; b=pool.setdefault(pid,[0.,0.,0.])
                for q,st in enumerate(('attempts','targets','carries')):b[q]+=.83**j*float(x.get(st) or 0)
        sumt=sum(x[1] for x in pool.values());sumr=sum(x[2] for x in pool.values())
        q=sorted([i for i,v in pool.items() if pos.get(i)=='QB' and v[0]>2],key=lambda p:(-pool[p][0],p))
        cur[team]={'names':names,'lookup':lookup,'pos':pos,'qb':q,'pool':pool,'total_target':sumt,'total_rush':sumr,'history':h}
    return cur
def effective(g,entry,now):
    out={}
    try:kick=utc(g['kickoff_utc'])
    except (KeyError,ValueError):return out
    if now>=kick:return out
    if not isinstance(entry,dict):return out
    reports=entry.get('reports',[])
    if not isinstance(reports,list):return out
    for report in reports:
        if not isinstance(report,dict):continue
        try:at=utc(report['known_at_utc']); team=report['team']; src=report['source']
        except (KeyError,TypeError,ValueError):continue
        if team not in (g['home'],g['away']) or not allowed(src) or not at<=now<kick:continue
        statuses=report.get('statuses',[])
        if not isinstance(statuses,list):continue
        for r in statuses:
            if not isinstance(r,dict):continue
            status=str(r.get('status','')).strip().lower().replace('/',' ')
            player=str(r.get('player','')).strip(); pid=str(r.get('gsis_id') or '')
            if not player and not IDS.fullmatch(pid):continue
            max_age=timedelta(days=7 if status in ('ir','injured reserve','reserve injured') else 3)
            if now-at>max_age:continue
            label=(_nm(player) or pid)
            who=(team,label)
            if who not in out or at>out[who]['known_at_value']:
                out[who]={**r,'team':team,'status_std':status,'known_at_value':at,'known_at_utc':at.isoformat(),'source':src}
            elif at==out[who]['known_at_value'] and status!=out[who]['status_std']:
                # Equal-time conflicts must not resolve alphabetically into a scratch.
                out[who]['status_std']='conflict'
    return out
def classify(g,entry,now,history):
    per=roster(history,g)
    rows=effective(g,entry,now)
    controls={};report=[];uncertain=[]
    for team,rt in per.items():
        sts={}; latest={}
        for (club,_),r in rows.items():
            if club!=team:continue
            pid=str(r.get('gsis_id') or ''); name=_nm(r.get('player',''))
            matches=rt['lookup'].get(name,set())
            if pid and not IDS.fullmatch(pid):pid=''
            if not pid and len(matches)==1:pid=next(iter(matches))
            if pid in rt['names'] and matches and pid not in matches:pid=''
            display={k:r.get(k) for k in ('team','player','known_at_utc','source')}
            display.update(player_id=pid or None,status=r['status_std'],in_recent_stats=pid in rt['pos'])
            report.append(display)
            if pid and (pid not in latest or r['known_at_value']>latest[pid]):
                latest[pid]=r['known_at_value'];sts[pid]=r['status_std']
            elif pid and r['known_at_value']==latest[pid] and sts[pid]!=r['status_std']:sts[pid]='conflict'
        out={p for p,v in sts.items() if v in OUT}
        qbs=rt['qb']; pool=rt['pool']
        active_candidate=[p for p in qbs if p not in out and sts.get(p) not in UNCERTAIN and sts.get(p)!='conflict']
        named=[p for p,v in sts.items() if v in STARTER and p in qbs and p not in out]
        old=qbs[0] if qbs else None
        starter=named[0] if len(named)==1 else None
        # A pregame status uncertainty can concern a recent co-lead, even when the presumed
        # backup logged more snaps in the previous two contests. Keep branch probability unknown.
        contested=[p for p in qbs[:2] if sts.get(p) in UNCERTAIN or sts.get(p)=='conflict']
        if not starter and not contested and out.intersection(qbs[:2]) and active_candidate:
            starter=active_candidate[0]
        ctr={'outs':out,'positions':rt['pos'],'target':set(),'rush':set(),'starter':starter}
        for p in out:
            prior=sorted([v for v in rt['history'] if v['id']==p], key=lambda v:(v['season'],v['week']),reverse=True)[:5]
            if len(prior)<3:continue
            use={(x['season'],x['week']) for x in prior}
            whole=[x for x in rt['history'] if (x['season'],x['week']) in use]
            tgt=sum(float(x.get('targets') or 0) for x in prior);carries=sum(float(x.get('carries') or 0) for x in prior)
            ttot=sum(float(x.get('targets') or 0) for x in whole);rtot=sum(float(x.get('carries') or 0) for x in whole)
            if rt['pos'][p] in ('WR','TE','RB') and ((ttot and tgt/ttot>=.15) or tgt/len(prior)>=4.5):ctr['target'].add(p)
            if rt['pos'][p]=='RB' and ((rtot and carries/rtot>=.35) or carries/len(prior)>=9):ctr['rush'].add(p)
        if out or starter:controls[team]=ctr
        # If an official confirmed starter exists, don't also offer the medically uncertain competitor as starter.
        if contested and not named:
            u=contested[0]; possible=[p for p in active_candidate if p!=u]
            uncertain.append({'team':team,'watched_id':u,'watched_player':rt['names'][u],
                'replacement_id':possible[0] if possible else None,'replacement_player':rt['names'][possible[0]] if possible else None,
                'uncertain_qb_ids':sorted(set(contested+qbs[:2])),'controls':ctr})
    return controls,report,uncertain
def inject_budget(rows,room,available,prior,capacity):
    if not len(available):return room
    for _ in range(len(available)):
        fit=np.maximum(capacity-rows[:,available],0.)
        valid=np.where(fit>1.e-12,prior[None,:],0.)
        z=valid.sum(axis=1,keepdims=True)
        a=np.minimum(fit,room[:,None]*np.divide(valid,z,out=np.zeros_like(valid),where=z>0))
        rows[:,available]+=a;room-=a.sum(axis=1)
        if np.max(room)<1.e-9:break
    return room
def safe_weights(w):
    lost=(w.sum(axis=1,keepdims=True)==0)[:,0,:]
    w[:,-1,:]=np.where(lost,1.,w[:,-1,:]);return w/w.sum(axis=1,keepdims=True)
def revise(profiles,original,g,seed):
    rng=np.random.default_rng(seed ^ 0x63ACDD9)
    stock=g['availability_controls']
    result=[]
    for club,(_,m,names),old in zip((g['away'],g['home']),profiles,original):
        if club not in stock:result.append(old);continue
        opt=stock[club];out=opt['outs']; ids=np.asarray(names[:-1],dtype=object)
        removed=np.flatnonzero([x in out for x in ids])
        b=np.diff(old,axis=1,prepend=np.zeros((len(old),1,3)))
        for k,t,frac in [(1,'target',ALPHA),(2,'rush',BETA)]:
            w=b[:,:,k]; transfer=[i for i,p in enumerate(ids) if p in opt[t]]
            vacancy=frac*w[:,transfer].sum(axis=1)
            total=w[:,removed].sum(axis=1)
            w[:,removed]=0.
            w[:,-1]+=total-vacancy
            elig=np.asarray([i for i,p in enumerate(ids) if p not in out and m[i,k]>2 and (k==1 or opt['positions'].get(p) in ('RB','FB'))],dtype=int)
            rank=np.maximum(m[elig,k],.001)**(GAMMA if k==1 else 1.)
            rem=inject_budget(w,vacancy.copy(),elig,rank,1. if k==1 else .72)
            w[:,-1]+=rem
        w=b[:,:,0]; nominated=opt.get('starter')
        if nominated and nominated in names and nominated not in out:
            winner=names.index(nominated)
            backups=[i for i,p in enumerate(ids) if p not in out and p!=nominated and opt['positions'].get(p)=='QB' and m[i,0]>2]
            shares=rng.choice(g['starter_shares'],size=len(w),replace=True)
            w[:]=0.;w[:,winner]=shares
            if backups:w[:,backups]=(1.-shares[:,None])*(m[backups,0]/m[backups,0].sum())[None,:]
            else:w[:,-1]=1.-shares
        else:
            vac=w[:,removed].sum(axis=1);w[:,removed]=0.;w[:,-1]+=vac
        assert np.all(np.abs(b.sum(axis=1)-1)<1.e-8) and np.min(b)>-1.e-8
        result.append(np.cumsum(b,axis=1))
    return result
def independent(game,rates,g,history,draws,seed,proe,entry,now,shares):
    ctr,report,uncertain=classify(g,entry,now,history)
    visible=lambda row,hidden:row.get('player_id') not in hidden or row.get('market') not in ('Passing Attempts','Passing Yards','Carries','Rushing Yards')
    info={**g,'availability_controls':ctr,'starter_shares':shares}
    result=game(rates,info,history,draws,seed,proe)
    scenarios=[]; hide=set()
    for x in uncertain:
        b=x['controls'];team=x['team']; p=x['watched_id']; back=x['replacement_id']; hide.update(x['uncertain_qb_ids'])
        cases=[('if_cleared_and_starts',p,b['outs']-{p})]
        if back:cases.append(('if_out_and_replacement_starts',back,b['outs']|{p}))
        for label,start,out in cases:
            conf={**ctr,team:{**b,'outs':out,'starter':start}}
            zz=game(rates,{**info,'availability_controls':conf},history,draws,seed,proe)
            assert zz['projected_total']==result['projected_total'] and zz['projected_margin']==result['projected_margin']
            names=set(x['uncertain_qb_ids'])
            scenarios.append({'team':team,'condition':label,'watched_player':x['watched_player'],'replacement_player':x['replacement_player'],
                            'starter_id':start,'excluded_out_player_ids':sorted(out),'probability_of_scenario':None,'player_rows':[r for r in zz['players'] if not visible(r,names)]})
    if hide:result['players']=[r for r in result['players'] if visible(r,hide)]
    result['availability']={'status':'conditional_qb' if uncertain else 'reported' if report else 'no_verified_report',
      'report_rows':report,'verified_out_player_ids':sorted({p for c in ctr.values() for p in c['outs']}),'scenarios':scenarios,'unconditional_players_hidden':sorted(hide),
      'score_adjustment':'none; controls change player allocation only'}
    return result
