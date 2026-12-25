from boundary import *
from collections import defaultdict
from itertools import combinations

def mandatory(data,requirements,quota):
    by_group=defaultdict(list)
    for requirement in requirements:
        sites=requirement.row.original|requirement.row.new
        groups={int(data['groups'][site]) for site in sites}
        if len(groups)==1:
            by_group[groups.pop()].append((sites,requirement))
    evidence={}
    for group,rows in by_group.items():
        if sum(2*item.half for sites,item in rows)<=quota[group]:continue
        best=0
        for size in range(1,len(rows)+1):
            for chosen in combinations(rows,size):
                if len(set().union(*(sites for sites,item in chosen)))!=sum(len(sites) for sites,item in chosen):continue
                value=sum(2*item.half for sites,item in chosen)
                if value>best:
                    best=value
                    witness=[dict(cells=item.row.cells,sites=sorted(sites),period=item.period,need=2*item.half) for sites,item in chosen]
        if best>quota[group]:
            evidence[group]=dict(required=best,quota=int(quota[group]),extra=int(best-quota[group]),witness=witness)
    return evidence

def archived(city,level,access,data,meta):
    folder=previous/'runs'/f'{city}_{level}_a{access}_CICA-R_r1'
    result=read(folder/'result.json')
    plan=np.load(folder/'plan.npy')
    assert result['source_sha256']==meta['source_sha256'] and result['demand_sha256']==meta['demand_sha256']
    assert result['plan_sha256']==hashlib.sha256(plan.tobytes()).hexdigest()
    assert result['status']=='optimal' and result['lower_bound']==result['cost']==charge(plan,len(data['cap']))
    validation=result['original_graph_validation']
    assert validation['verified_periods']==meta['periods'] and validation['service_feasible'] and validation['shared_access_feasible']
    return plan,result

def excess(data,plan,quota):
    usage=np.bincount(data['groups'],weights=plan,minlength=len(quota)).astype(int)
    return {int(group):int(usage[group]-quota[group]) for group in np.flatnonzero(usage>quota)}

def run():
    records=[]
    for city in CITIES:
        threshold=thresholds[city]
        for level in ['observed','shift4','shift16']:
            data,target,base,meta=case(city,level,100)
            baseline,source=archived(city,level,100,data,meta)
            ready,alternative=archived(city,level,75,data,meta)
            assert source['cost']==alternative['cost']
            high=data['quotas']*threshold//100
            low=data['quotas']*(threshold-1)//100
            assert not excess(data,ready,high)
            screen=ProjectionScreen(data)
            proof,cuts,count=screen.screen(target,low,laminar=True)
            assert proof and proof['kind']==read(root/f'{city}_CICA-R.json')['outcome']['proof']['kind']
            pool=pool_from(data,source['finite_supports']+alternative['finite_supports'])
            evidence=mandatory(data,list(screen.requirements(target,pool)),low)
            lower=sum(entry['extra'] for entry in evidence.values())
            locked=excess(data,baseline,low)
            flexible=excess(data,ready,low)
            upper=sum(flexible.values())
            assert 0<lower<=upper
            filename=f'{city}_{level}_witness.json'
            save(root/filename,dict(meta=meta,proof=proof,evidence=evidence,locked=locked,flexible=flexible,
                baseline_sha=source['plan_sha256'],ready_sha=alternative['plan_sha256'],
                substitutions=[(int(site),int(baseline[site]),int(ready[site])) for site in np.flatnonzero(ready!=baseline)]))
            row=dict(city=city,level=level,periods=meta['periods'],capital=source['cost'],threshold=threshold,
                locked_extra_at_threshold=sum(excess(data,baseline,high).values()),below=threshold-1,
                locked_extra=sum(locked.values()),free_lower=lower,free_upper=upper,exact=lower==upper,
                uniform_extra=int((high-low).sum()),changed_sites=int((ready!=baseline).sum()),certificate=proof['kind'])
            records.append(row)
            print(city,level,lower,upper,row['locked_extra'],row['locked_extra_at_threshold'],row['changed_sites'],flush=True)
    with (root/'decisions.csv').open('w',encoding='utf-8-sig',newline='') as file:
        writer=csv.DictWriter(file,fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)

