"""Replay city projects by building the raw demand-to-facility graph independently."""
import argparse
from fractions import Fraction
from itertools import product

import numpy as np

from recovery import extras
from v13 import CITIES, NEW, old, old_plan, prepare, tight_quota, write
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import maximum_flow


def raw_edges(city, r=800):
    # Reconstruct by coordinate distances without the production KD-tree or service oracle.
    return [np.flatnonzero(np.square(city.coords-c).sum(axis=1) <= r*r).tolist() for c in city.cells]


def replay(city, edges, p, y):
    nf,nd=len(p),len(edges)
    source,sink=0,1+nd+nf
    r=np.array([0]*nd + [1+i for i,e in enumerate(edges) for _ in e]+list(range(1+nd,sink)))
    c=np.array(list(range(1,nd+1))+[1+nd+j for e in edges for j in e]+[sink]*nf)
    cap=city.base+p
    big=np.full(sum(map(len,edges)),int(y.sum(axis=1).max())+1)
    return np.array([int(d.sum())-int(maximum_flow(csr_matrix((np.r_[d,big,cap],(r,c)),
                                            shape=(sink+1,sink+1)),source,sink).flow_value) for d in y])


def demand(raw, p, right):
    # Floor/ceil by exact quotient and remainder, excluding zero observations.
    whole, rem = np.divmod(raw*p.numerator,p.denominator)
    return whole+np.where(right,raw>0,rem>0)


def check_plan(city, edges, tag, row, y, menus, quota, price=4):
    path=city.path/row['plan']
    p=np.load(path)
    assert len(p)==len(menus)==len(city.groups)
    costs=np.array([dict(m)[v] for m,v in zip(menus,p)])
    used=np.zeros(len(quota),dtype=int)
    np.add.at(used,city.groups,p)
    top=np.maximum(used-quota,0)
    assert int(top.sum()) == row['access_units']
    assert round(row['objective']) == costs.sum()+price*top.sum()
    bad=replay(city,edges,p,y)
    assert not bad.any(), (tag,bad.max())
    return {'cost':int(costs.sum()+price*top.sum()),'design_periods':len(y),'unmet':0}


def subset_totals(menus, group, j):
    reachable={0}
    for k in group:
        if k==j:
            continue
        reachable={u+a for u,a in product(reachable,[a for a,_ in menus[k]])}
    return reachable


def audit_exclusion(city,edges):
    y=demand(city.raw,Fraction(6,5),False)
    menus=city.menus()
    excluded=[]
    for r in old(city,'investments_location_necessity20'):
        j=r['site']
        for witness in r.get('blockers',[]):
            S=witness['cells']
            neighbors=sorted({k for i in S for k in edges[i]})
            assert j in neighbors and j>=city.n
            groups={g:[k for k in neighbors if city.groups[k]==g] for g in {int(city.groups[k]) for k in neighbors}}
            limit=int(city.base[neighbors].sum())+sum(
                max(a for a in subset_totals(menus,n,j) if a<=city.quotas[g]) for g,n in groups.items())
            assert int(y[:,S].sum(axis=1).max())==witness['demand']
            assert limit == witness['capacity_without_site'] and limit<witness['demand']
        if r['proven_necessary']:
            assert r.get('blockers')
            excluded.append(int(j))
    return excluded


def audit(city):
    import json
    load=lambda tag: json.loads((city.path/f'{tag}.json').read_text(encoding='utf-8'))
    ratio=Fraction(old(city,'growth_joint')['ratio'])
    left,right=demand(city.raw,ratio,False),demand(city.raw,ratio,True)
    augmented,cells,_=extras(city,right)
    edges=raw_edges(city)
    ed_extra=raw_edges(augmented)
    assert edges==city.edges and ed_extra==augmented.edges
    row=load('recovery')
    q=tight_quota(city)
    normal=city.menus()
    advanced=city.menus(upgrade=True)
    add=[tuple((gain,c+(2 if gain else 0)) for gain,c in NEW)]*len(cells)
    verified={}
    specs={'access_only':(city,edges,normal,4),'technology_access':(city,edges,advanced,4),
           'candidate_access':(augmented,ed_extra,normal+add,4)}
    for tag,x in row['scenarios'].items():
        if tag in ('historical','blockers') or not x.get('plan'):
            continue
        model,e,m,w=specs.get(tag,(augmented,ed_extra,advanced+add,int(tag.removeprefix('joint_weight')) if tag.startswith('joint_weight') else 4))
        verified[tag]=check_plan(model,e,tag,x,right,m,q,w)
    for tag in ('left_current','left_expanded','retrofit_right'):
        if not (city.path/f'{tag}.json').exists():
            continue
        x=load('retrofit')[tag]
        if 'plan' in x:
            space,e,m=(city,edges,normal) if tag=='left_current' else (augmented,ed_extra,advanced+add)
            verified[tag]=check_plan(space,e,tag,x,right if tag=='retrofit_right' else left,m,q)
    plan=old_plan(city,'endpoint_joint')
    peaks=[]
    right_audit={}
    if row['original_blocking_sets']:
        S=row['original_blocking_sets'][0]['cells']
        idx=np.flatnonzero(right[:,S].sum(axis=1)==right[:,S].sum(axis=1).max())
        peaks=idx.tolist()
        i=S[0]
        for delta in (-1,0,1):
            stress=right.copy()
            stress[idx,i]=np.maximum(0,stress[idx,i]+delta)
            bad=replay(city,edges,plan,stress)
            right_audit[str(delta)]=dict(unmet=int(np.count_nonzero(bad)),max_deficit=int(bad.max()))
        nearby=edges[i]
        for delta in (-1,1):
            stress=plan.copy()
            if nearby:
                j=next((j for j in nearby if city.base[j]+stress[j]>0),nearby[0])
                stress[j]+=delta
            bad=replay(city,edges,stress,right)
            right_audit[f'capacity_{delta:+}']=dict(unmet=int(np.count_nonzero(bad)),max_deficit=int(bad.max()),physical_menu=False)
    excluded=audit_exclusion(city,edges)
    write(city.path/'independent_replay.json',dict(validated=verified,necessary_candidates=excluded,
                                              right_witness_peak_periods=peaks,right_perturbations=right_audit))
    print(city.name,len(verified),'replayed;',len(excluded),'necessary positions',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--city',required=True,choices=CITIES)
    audit(prepare(parser.parse_args().city))
