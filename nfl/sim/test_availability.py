"""Run with python -B test_availability.py."""
from datetime import datetime,timezone
import numpy as np
import availability as a
from engine import player_profiles
NOW=datetime(2026,12,9,16,tzinfo=timezone.utc)
G={'id':'2026_14_MIN_NE','week':14,'season':2026,'away':'MIN','home':'NE','kickoff_utc':'2026-12-11T01:15:00Z'}
A='00-111';B='00-222';R='00-333'
H=[]
for w in range(8,14):
    for pid,name,pos,att,tar,car in [(A,'Drake Maye','QB',20 if w<12 else 0,0,6),(B,'Tommy DeVito','QB',20 if w>=12 else 0,0,2),(R,'Healthy Back','RB',0,5,18)]:
        H.append(dict(id=pid,name=name,team='NE',week=w,season=2026,position=pos,attempts=att,targets=tar,carries=car))
def rep(status,when='2026-12-08T23:41:00Z',src='https://www.patriots.com/news/official'):
    return {'reports':[{'team':'NE','known_at_utc':when,'source':src,'statuses':[{'player':'Drake Maye','status':status}]}]}
def sim(_,g,history,draws,seed,proe):
    P=player_profiles(history,['MIN','NE'],2026,14)
    W=[np.tile(np.cumsum(a.safe_weights(np.ones((draws,len(p[0]),3))),axis=1),(1,1,1)) for p in P]
    Q=a.revise(P,W,g,seed) if g.get('availability_controls') else W
    rows=[]
    for c,(n,m,ids) in enumerate(P):
        b=np.diff(Q[c],axis=1,prepend=np.zeros((draws,1,3)))
        assert np.allclose(b.sum(1),1)
        for j,pid in enumerate(ids[:-1]):
            for k,label in [(0,'Passing Attempts'),(2,'Carries')]:
                if np.max(b[:,j,k])>0: rows.append(dict(player=n[j],player_id=pid,market=label))
    return dict(projected_total=47.,projected_margin=2.,players=rows)
def main():
    assert a.classify(G,rep('Out','2026-12-11T01:14Z'),NOW,H)[0]=={}
    assert a.classify(G,rep('Out','2026-12-01T01:14Z'),NOW,H)[0]=={}
    assert a.classify(G,rep('Out',src='https://fakepatriots.com'),NOW,H)[0]=={}
    assert a.classify(G,rep('Out','2026-12-08T23:41'),NOW,H)[0]=={}
    ctr,_,u=a.classify(G,rep('out'),NOW,H);assert A in ctr['NE']['outs'] and ctr['NE']['starter']==B and u==[]
    confirmed=a.independent(sim,{},G,H,100,42,{},rep('Out'),NOW,np.array([.9,1.]))
    assert A not in {p['player_id'] for p in confirmed['players']}
    assert confirmed['availability']['verified_out_player_ids']==[A]
    o=a.independent(sim,{},G,H,100,42,{},rep('DNP'),NOW,np.array([.9,1.]))
    assert o['availability']['status']=='conditional_qb'
    assert all(q['player_id'] not in (A,B) for q in o['players'])
    plans=o['availability']['scenarios'];assert len(plans)==2
    assert plans[0]['starter_id']==A and plans[1]['starter_id']==B and plans[1]['excluded_out_player_ids']==[A]
    assert all(p['player_id']!=A for p in plans[1]['player_rows'])
    assert o['projected_total']==47
    print('8 staging assertions passed (official cutoff, stale, unsafe, unknown, DNP branches, Out and budgets)')
if __name__=='__main__': main()
