"""NFL snap-level Monte Carlo research simulator. No sportsbook odds are inputs."""
import argparse, json, math
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from availability import load_file, safe_weights, revise, independent
from snap_weather_totals import config, display
from scipy.special import expit, logit

COLS='game_id week posteam season_type qtr down ydstogo yardline_100 score_differential half_seconds_remaining game_seconds_remaining play_type qb_dropback rush_attempt pass_attempt sack interception fumble_lost complete_pass air_yards yards_after_catch yards_gained punt_attempt field_goal_attempt field_goal_result kick_distance touchback kickoff_attempt drive home_score away_score home_team away_team no_huddle out_of_bounds fixed_drive pass_oe penalty extra_point_result'.split()
MARKETS=('Passing Attempts','Passing Yards','Targets','Receptions','Receiving Yards','Carries','Rushing Yards')
ALIASES={'JAC':'JAX','LA':'LAR','WSH':'WAS','OAK':'LV','SD':'LAC','STL':'LAR'}
def team(s):return ALIASES.get(s,s)
def design(down,dist,field,diff,left,half):
    return np.column_stack((down==2,down==3,down==4,np.clip(dist,0,25)/10,
        np.clip(field,0,100)/100,np.clip(diff,-28,28)/14,(left<600)*(diff<0),
        (left<600)*(diff>0),(half<120)*(diff<=0),(half<120)*(diff>0),
        (down>=3)*(dist>=7)))
def sig(x):return 1/(1+np.exp(-np.clip(x,-25,25)))
def read_pbp(cache, years):
    return pd.concat([pd.read_parquet(cache/f'pbp_{y}.parquet',columns=COLS) for y in years],ignore_index=True)
def fit(x):
    x=x[x.season_type=='REG']; legal=x[x.down.between(1,4)&x.posteam.notna()]
    scr=legal[legal.play_type.isin(['pass','run'])].copy()
    drop=scr.qb_dropback.fillna(0).eq(1)
    fit=scr[scr[['down','ydstogo','yardline_100','score_differential','game_seconds_remaining','half_seconds_remaining']].notna().all(axis=1)]
    clf=LogisticRegression(C=.75,max_iter=250).fit(design(*[fit[c].to_numpy() for c in ['down','ydstogo','yardline_100','score_differential','game_seconds_remaining','half_seconds_remaining']]),fit.qb_dropback.fillna(0).eq(1))
    passrows=scr[drop]; comp=passrows[passrows.complete_pass.eq(1)].dropna(subset=['air_yards','yards_after_catch'])
    rg=scr.loc[~drop,'yards_gained'].dropna().clip(-20,99).to_numpy()
    fourth=legal[legal.down.eq(4)&legal.play_type.isin(['run','pass','punt','field_goal'])].copy()
    fourth['go']=fourth.play_type.isin(['run','pass']).astype(int)
    fkey=[pd.cut(fourth.ydstogo,[-1,1,3,6,200],labels=False),pd.cut(fourth.yardline_100,[-1,28,43,60,110],labels=False)]
    fg=legal[legal.field_goal_attempt.eq(1)&legal.kick_distance.between(15,75)].copy()
    fg['made']=fg.field_goal_result.eq('made').astype(int)
    kick=LogisticRegression(C=8).fit((fg.kick_distance.to_numpy()[:,None]-45)/10,fg.made)
    go=np.full((4,4),.16)
    for (a,b),q in fourth.groupby(fkey, observed=True).go.agg(['size','sum']).iterrows():
        go[int(a),int(b)]=(q['sum']+5)/(q['size']+30)
    fs=legal[legal.punt_attempt.eq(1)]; kicks=x[x.kickoff_attempt.eq(1)]
    return dict(coeff=clf.coef_[0],inter=clf.intercept_[0],air=comp.air_yards.clip(-12,65).to_numpy(),
      yac=comp.yards_after_catch.clip(-8,85).to_numpy(),rush=rg,go=go,fg=(kick.intercept_[0],kick.coef_[0,0]),
      sack=passrows.sack.fillna(0).mean(),int_rate=passrows.interception.fillna(0).mean(),
      catch=passrows.complete_pass.fillna(0).sum()/max(1,len(passrows)-passrows.sack.fillna(0).sum()-passrows.interception.fillna(0).sum()),
      pass_fumble=passrows.fumble_lost.fillna(0).mean(),rush_fumble=scr[~drop].fumble_lost.fillna(0).mean(),
      oob=scr.out_of_bounds.fillna(0).mean(), touchback=float(kicks.touchback.fillna(0).mean()),
      n_plays=len(scr),n_games=x.game_id.nunique(),
      xp=float(x.loc[x.extra_point_result.isin(['good','failed','blocked']),'extra_point_result'].eq('good').mean()),
      fit_fourth=len(fourth),fit_fg=len(fg),punt_rows=len(fs))
def player_profiles(h, clubs, season, week):
    out=[]
    for c in clubs:
        eligible=[r for r in h if team(r.get('team'))==team(c) and (r['season'],r['week'])<(season,week)]
        cur=set(sorted({(r['season'],r['week']) for r in eligible},reverse=True)[:6])
        rs=[r for r in eligible if (r['season'],r['week']) in cur]
        gs=defaultdict(lambda:[0.,0.,0.])
        names={}
        for r in rs:
            k=r['id'];names[k]=r['name']
            rec=sorted(cur,reverse=True).index((r['season'],r['week']));w=.83**rec
            for i,s in enumerate(('attempts','targets','carries')): gs[k][i]+=w*(r.get(s) or 0)
        selected=set()
        for j in range(3):
            selected.update(k for k,a in sorted(gs.items(),key=lambda v:-v[1][j])[:(3 if j==0 else 8)] if a[j]>2)
        keys=sorted(selected,key=lambda k:names[k]); mat=np.array([gs[k] for k in keys]+[[0.,0.,0.]])
        dropped=np.sum([gs[k] for k in gs if k not in selected],axis=0) if len(gs)>len(selected) else np.zeros(3);mat[-1]=dropped+.05
        out.append(([names[k] for k in keys]+['Other / unassigned'],mat,keys+['__other__']))
    return out
def ended_periods(q, finish):
    # Capture before any mutation: a Q1 -> Q2 transition cannot also be halftime.
    prior=q[finish].copy()
    return (finish[np.isin(prior,[1,3])], finish[prior==2],
            finish[prior==4], finish[prior==5])

def game(m,g,history,draws,seed,proe=None,keep_players=True):
    rnd=np.random.default_rng(seed); n=draws; idx=np.arange(n);clubs=[g['away'],g['home']]
    prof=player_profiles(history,clubs,g['season'],g['week']) if keep_players else None
    player_stats=[np.zeros((n,len(a[0]),7),dtype=np.int16) for a in prof] if prof else None
    weights=[np.cumsum(safe_weights(rnd.gamma(np.maximum(a[1]*.38,.012),1,size=(n,*a[1].shape))),axis=1) for a in prof] if prof else None
    if prof and g.get('availability_controls'):
        weights=revise(prof,weights,g,seed)
    def credit(i,poss,channel,stat,val=1, secondary=None):
        if len(i)==0 or weights is None:return
        for c in (0,1):
            mask=poss==c;ii=i[mask];w=weights[c]
            if not len(ii):continue
            pl=np.minimum((w[ii,:,channel] < rnd.random(len(ii))[:,None]).sum(axis=1),w.shape[1]-1)
            player_stats[c][ii,pl,stat]+=val[mask] if type(val) is np.ndarray else val
            if secondary:
                for col, added in secondary:player_stats[c][ii,pl,col]+=added[mask]
    e=[g.get('away_efficiency') or {},g.get('home_efficiency') or {}]
    adj=np.array([[float(np.clip(.65*e[c].get('off_'+k+'_epa',0)+.45*e[1-c].get('def_'+k+'_epa',0),-.4,.4)) for k in ('pass','rush')] for c in range(2)])
    form=rnd.normal(0,.76,size=(n,2)); tempo=rnd.normal(0,3.8,size=n)
    home=np.zeros(n,np.int16); away=home.copy(); q=np.ones(n,np.int8); clock=np.full(n,900,np.int16)
    poss=rnd.integers(0,2,n,dtype=np.int8); first=poss.copy(); yard=np.full(n,70,np.int16); down=np.ones(n,np.int8); dist=np.full(n,10,np.int16); to=np.full((n,2),3,np.int8)
    drives=np.ones(n,np.int16); plays=np.zeros(n,np.int16); turnovers=plays.copy()
    pend=np.ones(n,bool);done=np.zeros(n,bool); overtime=np.zeros(n,bool); ot_ended=np.zeros((n,2),bool); ot_initial=np.zeros(n,np.int8); warning=np.zeros(n,bool)
    def award(i,p,val):
        home[i]+=np.where(p==1,val,0).astype(np.int16);away[i]+=np.where(p==0,val,0).astype(np.int16)
    def switch(i,p,yy,kick=False,retain=False):
        if not len(i):return
        inot=q[i]==5
        if np.any(inot):
            io=i[inot];po=p[inot]
            if g['season']<2025:
                # Before 2025 the opening offensive touchdown ended regular-season OT.
                complete=(home[io]!=away[io])&ot_ended[io].any(axis=1)
            else:complete=(home[io]!=away[io])&(ot_ended[io].sum(axis=1)+~ot_ended[io,po]>=2)
            ot_ended[io,po]=True;done[io[complete]]=True
        poss[i]=p if retain else 1-p;yard[i]=np.clip(yy,1,99);down[i]=1;dist[i]=np.minimum(yard[i],10);drives[i]+=1;pend[i]=kick
    weather=g.get('weather_delta_total_overlay',{})
    for step in range(450):
        i=idx[~done]
        if not len(i):break
        ko=i[pend[i]]
        if len(ko):
            tb=rnd.random(len(ko))<(np.clip(m['touchback'],.25,.7) if g['season']<2025 else .40)
            ret=np.clip(np.rint(rnd.normal(29 if g['season']>=2024 else 24,8,len(ko))),5,80).astype(int)
            yard[ko]=100-np.where(tb,35 if g['season']>=2025 else 30 if g['season']==2024 else 25,ret)
            dist[ko]=np.minimum(yard[ko],10);pend[ko]=False;clock[ko]-=np.where(tb,0,6)
        i=idx[~done];p=poss[i].copy(); D=down[i].copy();Y=yard[i].copy();L=dist[i].copy()
        diff=(home[i]-away[i])*np.where(p==1,1,-1)
        half=clock[i]+np.where(q[i]%2==1,900,0);remain=clock[i]+(4-q[i].astype(int))*900
        half=np.where(q[i]==5,clock[i],half);remain=np.where(q[i]==5,clock[i],remain)
        hurried=((half<130)&(diff<=0))|((remain<480)&(diff<=-9))
        kneel=(q[i]==4)&(diff>0)&(Y<99)&(clock[i]<=np.maximum(0,(4-D-to[i,1-p])*40+2))
        spike=(half<45)&(diff<=0)&(diff>=-3)&(Y<=58)&(to[i,p]==0)&(D<4)&(rnd.random(len(i))<.22)
        fg_dist=Y+17
        pfg=sig(m['fg'][0]+m['fg'][1]*(fg_dist-45)/10+weather.get('fg',0))
        fourth=D==4; go=m['go'][np.digitize(L,[2,4,7]),np.digitize(Y,[29,44,61])]
        go=np.clip(go+.08*(remain<600)*(diff<0)+.58*(remain<200)*(diff<-3)+.12*(remain<130)*(diff<0),.02,.99)
        endkick=(half<23)&(Y<45)&((q[i]==2)|((diff<=0)&(diff>=-3)))&~kneel
        choice_go=rnd.random(len(i))<go
        fg=(endkick|(fourth&~choice_go&(Y<=44)&((pfg>.42)|(half<40))&~((remain<150)&(diff<-3))))&~kneel
        punt=fourth&~choice_go&~fg&~kneel&~((remain<165)&(diff<0))
        play=~(fg|punt|kneel|spike)
        xf=design(D,L,Y,diff,remain,half)
        teamproe=np.array([(proe or {}).get(c,0) for c in clubs])
        pas=play&(rnd.random(len(i))<sig(m['inter']+xf@m['coeff']+teamproe[p]*.022+weather.get('pass',0)))
        run=play&~pas; sack=pas&(rnd.random(len(i))<np.clip(m['sack']-adj[p,0]*.05,.025,.16))
        intr=pas&~sack&(rnd.random(len(i))<np.clip(m['int_rate']-adj[p,0]*.022,.008,.06))
        att=pas&~sack; targets=att&~intr&(rnd.random(len(i))>.055)
        catch_base=np.clip(m['catch']+.035+adj[p,0]*.17+form[i,p]*.017,.42,.83)
        catch_p=expit(logit(catch_base)+weather['catch']) if weather.get('catch') else catch_base
        caught=targets&(rnd.random(len(i))<catch_p)
        yr=rnd.integers(0,len(m['air']),len(i)); pr=np.rint(m['air'][yr]+m['yac'][yr]+adj[p,0]*5+m.get('cal_gain',0)+form[i,p]+(.38 if not g.get('neutral',False) else 0)*p+weather.get('comp_gain',0))
        rr=np.rint(m['rush'][rnd.integers(0,len(m['rush']),len(i))]+adj[p,1]*5+m.get('cal_gain',0)*.55+form[i,p]*.45+weather.get('rush_gain',0))
        gain=np.select([caught,run,sack,kneel],[pr,rr,-rnd.integers(3,12,len(i)),-1],0).astype(np.int16)
        rawgain=gain.copy()
        # Accepted penalty mechanisms: pre-snap replay; offensive holding; DPI/automatic first.
        pen=play&(rnd.random(len(i))<.064); penr=rnd.random(len(i))
        pre=pen&(penr<.29);offs=pen&(penr>=.29)&(penr<.43);hold=pen&(penr>=.43)&(penr<.73);dpi=pen&(penr>=.73)&pas
        gain=np.where(pre,-5,np.where(offs,5,np.where(hold,-10,np.where(dpi,rnd.integers(7,26,len(i)),gain))))
        accepted=pre|offs|hold|dpi
        gain=np.where(accepted,np.maximum(-np.maximum(1,(100-Y)//2),np.minimum(Y-1,gain)),gain)
        has_play=play&~accepted
        ff=has_play&~intr&(rnd.random(len(i))<np.where(pas,m['pass_fumble'],m['rush_fumble'])) & ~(pas&~(caught|sack))
        turn=(intr&has_play)|ff
        scr=~(fg|punt|pre|offs|hold|dpi)
        plays[i]+=scr.astype(np.int16);turnovers[i]+=turn.astype(np.int16)
        yards_credit=np.minimum(rawgain,Y).astype(np.int16)
        qba=att&has_play
        credit(i[qba],p[qba],0,0,1,[(1,np.where(caught[qba],yards_credit[qba],0))])
        ta=targets&has_play
        credit(i[ta],p[ta],1,2,1,[(3,caught[ta].astype(np.int16)),(4,np.where(caught[ta],yards_credit[ta],0))])
        ca=run&has_play
        credit(i[ca],p[ca],2,5,1,[(6,yards_credit[ca])])
        make=fg&(rnd.random(len(i))<pfg); miss=fg&~make
        td=scr&~turn&(gain>=Y); safety=scr&~turn&(Y-gain>=100)
        # PAT is the default; use two after a TD when selected late-game score differences warrant it.
        after=diff+6; two=td&(q[i]>=4)&np.isin(after,[-8,-5,-2,1,5])
        pat=np.where(two,2*(rnd.random(len(i))<.47),rnd.random(len(i))<m['xp'])
        effective=(gain>=L)|dpi; ordinary=~(fg|punt|turn|td|safety)
        new_y=np.clip(Y-gain,1,99)
        fail=ordinary&fourth&~effective&~(pre|offs|hold)
        stay=ordinary&~fail
        yard[i[stay]]=new_y[stay]; down[i[stay]]=np.where(effective[stay],1,D[stay]+~(pre|offs|hold)[stay]);dist[i[stay]]=np.where(effective[stay],np.minimum(new_y[stay],10),np.minimum(new_y[stay],L[stay]-gain[stay]))
        clock_cost=np.where(pre|offs,0,np.where(fg|punt,7,np.where(pas&~caught&~sack,5,np.where(spike,2,6))))
        running=stay&((run|caught|sack|kneel)&~accepted)
        oob=running&~kneel&(((q[i]==2)&(clock[i]<=120))|((q[i]==4)&(clock[i]<=300))|(q[i]==5))&(rnd.random(len(i))<m['oob']*(1.0+hurried*.65))
        stopp=running&~oob&(q[i]>=4)&(clock[i]<=135)&(diff>0)&(to[i,1-p]>0)
        to[i[stopp],1-p[stopp]]-=1
        attack_to=running&~oob&~stopp&hurried&(half<=55)&(to[i,p]>0)&~kneel
        to[i[attack_to],p[attack_to]]-=1
        runoff=np.where(kneel,39,np.clip((np.where(hurried,12,np.where((q[i]==4)&(diff>7)&(clock[i]<540),39,m.get('pace',36)))+tempo[i]+rnd.normal(0,4,len(i))).round(),6,40))
        cost=clock_cost+np.where(running&~oob&~stopp&~attack_to,runoff,0)
        hitwarn=np.isin(q[i],[2,4])&~warning[i]&(clock[i]>120)&(clock[i]-cost<120)
        warning[i[hitwarn]]=True
        clock[i]=np.where(hitwarn,120,clock[i]-cost).astype(np.int16)
        award(i[td],p[td],6+pat[td]);award(i[make],p[make],3);award(i[safety],1-p[safety],2)
        if g['season']<2025:
            sudden=td&(q[i]==5)&~ot_ended[i].any(axis=1);done[i[sudden]]=True
        done[i[safety&(q[i]==5)&~ot_ended[i].any(axis=1)]]=True
        scored=td|make|safety;switch(i[scored],p[scored],70,True)
        net=np.clip(np.rint(rnd.normal(40.5,9,len(i))),10,75).astype(int)
        punt_y=np.where(Y-net<=0,80,100-(Y-net));switch(i[punt],p[punt],punt_y[punt])
        missed_y=100-np.clip(Y+7,8,80);switch(i[miss],p[miss],missed_y[miss])
        ret=np.where(intr,np.clip(rnd.gamma(1.5,7,len(i)),0,55),0).astype(int)
        returned=np.clip(np.where(intr,Y-np.maximum(1,m['air'][yr]),new_y)+ret,1,100)
        def_td=turn&(returned>=100)&(rnd.random(len(i))<.64)
        award(i[def_td],1-p[def_td],7);done[i[def_td&(q[i]==5)]]=True
        switch(i[def_td],p[def_td],70,True,retain=True)
        dead=turn&~def_td;switch(i[dead],p[dead],100-returned[dead]);switch(i[fail],p[fail],100-new_y[fail])
        finish=i[(clock[i]<=0)&~done[i]]
        change,halftime,reg,ot_expired=ended_periods(q,finish)
        q[change]+=1;clock[change]=900;warning[change]=False
        q[halftime]=3;clock[halftime]=900;poss[halftime]=1-first[halftime];yard[halftime]=70;down[halftime]=1;dist[halftime]=10;to[halftime]=3;warning[halftime]=False;pend[halftime]=True;drives[halftime]+=1
        tied=home[reg]==away[reg];done[reg[~tied]]=True
        ot=reg[tied];overtime[ot]=True;q[ot]=5;clock[ot]=600;poss[ot]=rnd.integers(0,2,len(ot));ot_initial[ot]=poss[ot];yard[ot]=70;down[ot]=1;dist[ot]=10;to[ot]=2;pend[ot]=True;drives[ot]+=1
        done[ot_expired]=True
    if not done.all():raise RuntimeError('non-terminating trial')
    margin=home-away;total=home+away
    def quant(x):return [float(v) for v in np.quantile(x,[.1,.5,.9])]
    result=dict(id=g['id'],home=g['home'],away=g['away'],kickoff_utc=g['kickoff_utc'],
      projected_home=float(home.mean()),projected_away=float(away.mean()),projected_margin=float(margin.mean()),projected_total=float(total.mean()),p_home=float((margin>0).mean()),p_away=float((margin<0).mean()),p_tie=float((margin==0).mean()),p_overtime=float(overtime.mean()),margin_sd=float(margin.std()),total_sd=float(total.std()),metrics=dict(plays=float(plays.mean()),drives=float(drives.mean()),turnovers=float(turnovers.mean()),points_per_drive=float(total.mean()/drives.mean())),ranges=dict(home=quant(home),away=quant(away),total=quant(total),margin=quant(margin)),players=[])
    if prof:
        for c,(names,_,ids) in enumerate(prof):
            for j,name in enumerate(names[:-1]):
                for k,market in enumerate(MARKETS):
                    a=player_stats[c][:,j,k]
                    if a.mean()<=.035:continue
                    v=quant(a)
                    result['players'].append(dict(player=name,player_id=ids[j],team=clubs[c],market=market,mean=round(float(a.mean()),2),p10=v[0],p50=v[1],p90=v[2]))
    return result

def actual_aggregate(raw,ids):
    x=raw[raw.game_id.isin(ids)&raw.season_type.eq('REG')]; out={}
    for gid,z in x.groupby('game_id'):
        plays=z[z.down.between(1,4)&z.play_type.isin(['pass','run','qb_kneel','qb_spike'])]
        drives=z[z.down.between(1,4)&z.play_type.isin(['pass','run','qb_kneel','qb_spike','punt','field_goal'])]
        final=z[['home_score','away_score']].dropna().iloc[-1]
        dc=drives[['posteam','fixed_drive']].drop_duplicates().dropna().shape[0]; total=final.sum()
        out[gid]=dict(plays=len(plays),drives=dc,turnovers=int((plays.interception.eq(1)|plays.fumble_lost.eq(1)).sum()),
           points_per_drive=(float(total/dc) if dc else None),total=float(total),margin=float(final.iloc[0]-final.iloc[1]),overtime=float(z.qtr.gt(4).any()))
    return out

def summarize_sample(result,actual):
    if not actual:return None
    keys=['plays','drives','turnovers','points_per_drive','total','margin','overtime']
    val=lambda s,k:s['metrics'][k] if k in s['metrics'] else s[{'total':'projected_total','margin':'projected_margin','overtime':'p_overtime'}[k]]
    shared=[(s,actual[g]) for g,s in result.items() if g in actual]
    calc={k:dict(simulated=round(float(np.mean([val(s,k) for s,a in shared])),4),observed=round(float(np.mean([a[k] for s,a in shared])),4)) for k in keys}
    return dict(games=len(shared),metrics=calc,
                margin_mae=round(float(np.mean([abs(s['projected_margin']-a['margin']) for s,a in shared])),4),
                total_mae=round(float(np.mean([abs(s['projected_total']-a['total']) for s,a in shared])),4),
                margin_residual_sd=round(float(np.std([s['projected_margin']-a['margin'] for s,a in shared])),4),
                total_residual_sd=round(float(np.std([s['projected_total']-a['total'] for s,a in shared])),4),
                game_ids=sorted(actual))
def fit_pace_score(rates, training, seed):
    # Match pace and scoring on PRE-holdout games only, using a fixed coarse grid.
    ids=sorted(training.loc[training.season_type.eq('REG'),'game_id'].unique())
    use=[ids[i] for i in np.linspace(0,len(ids)-1,12,dtype=int)]
    actual=actual_aggregate(training,set(use))
    league=actual_aggregate(training,set(ids))
    targets={k:float(np.mean([r[k] for r in league.values()])) for k in ('plays','total','turnovers','drives','points_per_drive')}
    candidates=[]
    for pace in (31,35,39):
        for gain in (0.,.55,1.1):
            r={**rates,'pace':pace,'cal_gain':gain}; sims=[]
            for j,id in enumerate(use):
                yy,ww,away,home=id.split('_')
                g=dict(id=id,season=int(yy),week=int(ww),away=away,home=home,kickoff_utc=None,neutral=False)
                sims.append(game(r,g,[],512,seed+81000+j,keep_players=False))
            av={k:float(np.mean([p['metrics'][k] if k!='total' else p['projected_total'] for p in sims])) for k in targets}
            loss=sum(((av[k]-targets[k])/scale)**2 for k,scale in [('plays',4),('total',3),('turnovers',.8),('drives',3),('points_per_drive',.3)])
            candidates.append((loss,pace,gain,av))
    _,pace,gain,av=min(candidates,key=lambda q:q[0]);rates.update(pace=pace,cal_gain=gain)
    return dict(seasons=[2020,2021,2022,2023],actual_games=len(league),sample_games=len(actual),draws_per_game=512,
                pace_runoff_seconds=pace,gain_adjustment=gain,actual=targets,simulated=av)

def tendencies(frame,season,week,clubs):
    z=frame[(frame.week<week)&frame.play_type.isin(['pass','run'])&frame.pass_oe.notna()].copy()
    z['team']=z.posteam.map(team)
    return {c:float(np.clip(z.loc[z.team.eq(c),'pass_oe'].mean() if z.team.eq(c).any() else 0,-12,12)) for c in clubs}
def main():
    a=argparse.ArgumentParser()
    a.add_argument('--cache',type=Path,default=Path('../model/cache'))
    a.add_argument('--model',type=Path,default=Path('../model/forecasts.json'))
    a.add_argument('--replay',type=Path,default=Path('../model/replay.json'))
    a.add_argument('--history',type=Path,default=Path('../history/data.json'))
    a.add_argument('--weather',type=Path,help='Verified hourly NWS source, default disabled')
    a.add_argument('--weather-venues',type=Path,help='Shared allowlisted fixed-outdoor stadium registry')
    a.add_argument('--injuries',type=Path,help='Same official pregame injuries manifest as the NFL game model')
    a.add_argument('--out',type=Path,default=Path('forecasts.json'))
    a.add_argument('--draws',type=int,default=10000);a.add_argument('--holdout-games',type=int,default=12)
    a.add_argument('--seed',type=int,default=6819); p=a.parse_args()
    if p.draws<100 or p.holdout_games<0:raise SystemExit('invalid replay options')
    if p.holdout_games and not p.replay.exists():raise SystemExit('missing replay (or set --holdout-games 0)')
    fore=json.loads(p.model.read_text()); h=json.loads(p.history.read_text())['players']
    season,week=fore['season'],fore['week']; training=read_pbp(p.cache,range(2020,2024));rates=fit(training); calibration=fit_pace_score(rates,training,p.seed)
    live=read_pbp(p.cache,[season]); tg=tendencies(live,season,week,{x[k] for x in fore['games'] for k in ('home','away')})
    current=[g for g in fore['games'] if g['season']==season and g['week']==week]
    preds={}
    source=load_file(p.injuries) if p.injuries else {}
    shares=np.array(json.loads((Path(__file__).parent/'qb_starter_share_v1.json').read_text())['shares']) if p.injuries else None
    now=datetime.now(timezone.utc)
    wx=config(p.cache/'games.csv',p.weather_venues,p.weather) if p.weather and p.weather_venues else None
    for j,g in enumerate(current):
        if p.injuries:
            preds[g['id']]=independent(game,rates,g,h,p.draws,p.seed+j,tg,source.get(g['id'],{}),now,shares)
        else:preds[g['id']]=game(rates,g,h,p.draws,p.seed+j,tg)
        if wx is not None:display(preds[g['id']],game,rates,g,h,p.draws,p.seed+j,tg,now,wx)
    cv=None
    if p.holdout_games:
        replay=json.loads(p.replay.read_text())['games']
        history_years=sorted({g['season'] for g in replay})
        hold=read_pbp(p.cache,history_years)
        rows=sorted(replay,key=lambda r:r['kickoff_utc'])
        positions=np.linspace(0,len(rows)-1,min(p.holdout_games,len(rows)),dtype=int)
        selected=[rows[i] for i in positions]; res={}
        for j,g in enumerate(selected):
            year_frame=hold[hold.game_id.str.startswith(f"{g['season']}_")]
            proe=tendencies(year_frame,g['season'],g['week'],[g['home'],g['away']])
            res[g['id']]=game(rates,g,[],p.draws,p.seed+31000+j,proe,keep_players=False)
        cv=summarize_sample(res,actual_aggregate(hold,set(res)))
    version='NFL Snap Simulator v0.1 + availability' if p.injuries else 'NFL Snap Simulator v0.1'
    payload=dict(version=version,asof_utc=datetime.now(timezone.utc).isoformat(),season=season,week=week,draws=p.draws,games=preds,
      validation=dict(label='Chronological evenly spaced historical sample, diagnostic only',training_seasons=[2020,2021,2022,2023],holdout_seasons=history_years if cv else [],draws_per_game=p.draws,aggregate=cv,training_calibration=calibration,verified_sharp_benchmark=False),
      coverage=dict(league_fit_games=rates['n_games'],league_fit_snaps=rates['n_plays'],league_fit_fourth=rates['fit_fourth'],league_fit_fg=rates['fit_fg'],weather='not used; no verified point-in-time inputs',altitude='not used',roster='timestamped official pregames only; player availability and conditional QB workload' if p.injuries else 'last six prior club games, no confirmed active roster adjustment',
        source='https://github.com/nflverse/nflverse-data',rules='https://operations.nfl.com/rules-officiating/2026-nfl-rulebook',
        notes=['Fitted logistic dropback calls, empirical completed-pass air/YAC and rush outcomes, fourth-down go rates and kick-distance logistic model.',
               'Team EPA adjusts play outcomes, historical team PROE shifts pass calling, and player opportunities share possessions and a game-level Dirichlet draw.',
               'No charting for routes, coverage, line win rates, or coordinator assignments. Penalties, clock, kickoff-return and punt mechanisms are approximate.',
               'Regular-season overtime only. Role estimates are projections, not confirmed starter allocations. No sportsbook inputs or paper selections.']))
    p.out.write_text(json.dumps(payload,separators=(',',':'),allow_nan=False)+'\n')
    print(json.dumps(dict(games=len(current),player_rows=sum(len(r['players']) for r in preds.values()),validation=cv)))
if __name__=='__main__':main()
