from decisions import *
import gurobipy as gp
from certifier import Certifier

def optimize(city,level,env,frontier=False):
    data,target,base,meta=case(city,level,100)
    baseline,source=archived(city,level,100,data,meta)
    ready,alternative=archived(city,level,75,data,meta)
    quota=data['quotas']*(thresholds[city]-1)//100
    if tag!="_tight":
        quota=data["quotas"].copy()
        if tag=="_59":quota[59]=int(tag[2:])
    pool=pool_from(data,source['finite_supports']+alternative['finite_supports'])
    screen=ProjectionScreen(data)
    count=len(baseline)
    old=len(data['cap'])
    checker=Certifier(data,cache=False)
    with gp.Model(env=env) as model:
        model.Params.Threads=1
        model.Params.MIPGap=model.Params.MIPGapAbs=0
        model.Params.Seed=0
        units=np.where(np.arange(count)<old,2,4)
        first=model.addVars(count,vtype=gp.GRB.BINARY)
        second=model.addVars(count,vtype=gp.GRB.BINARY)
        extra=model.addVars(len(quota),vtype=gp.GRB.INTEGER,lb=0)
        increments=[]
        prices=[]
        changes=[]
        for site,step in enumerate(units):
            model.addConstr(first[site]+second[site]<=1)
            increments.append(int(step)*(first[site]+2*second[site]))
            prices.append((5 if site<old else 13)*first[site]+(8 if site<old else 23)*second[site])
            changes.append([first[site]+second[site],1-first[site],1-second[site]][baseline[site]//step])
        for group,limit in enumerate(quota):
            model.addConstr(gp.quicksum(increments[site] for site in np.flatnonzero(data['groups']==group))<=int(limit)+extra[group])
        cost=gp.quicksum(prices)
        budget=model.addConstr(cost<=source['cost'])
        model.setObjective((count+1)*extra.sum()+gp.quicksum(changes))
        known=set()
        results=[]
        model.remove(budget)
        r=extra.sum()
        for mode in ['cost','min','price']:
            if mode=='cost':model.setObjective(100000*cost+r)
            elif mode=='min':model.setObjective(1000000*r+cost)
            else:
                if len(results)==1 or results[0]['extra']==results[1]['extra']:break
                model.setObjective(2*cost+5*r)
            rounds=0
            while True:
                rounds+=1
                for req in screen.requirements(target,pool):
                    if req.row.cells in known:continue
                    model.addConstr(gp.quicksum(increments[site] for site in req.row.original|req.row.new)>=2*req.half)
                    known.add(req.row.cells)
                model.optimize()
                assert model.Status==gp.GRB.OPTIMAL
                plan=np.array([round(expr.getValue()) for expr in increments])
                failures=0
                if frontier and [(int(site),int(baseline[site]),int(plan[site])) for site in np.flatnonzero(plan!=baseline)]==[tuple(item) for item in prior[1]['changes']]:
                    verification='matches previously verified minimum-resource plan'
                elif False:
                    verification='exact match to archived full replay'
                else:
                    verification='fresh full graph'
                    for demand in target:
                        loss,witness=checker.one(plan,demand)
                        if loss:
                            cells=tuple(sorted(witness['demand_cells']))
                            assert cells not in known
                            pool.update(pool_from(data,[cells]))
                            failures+=1
                            if failures>=5:break
                if failures:continue
                additions=excess(data,plan,quota)
                changed=int(np.count_nonzero(plan!=baseline))
                primary=charge(plan,old)
                assert round(model.ObjBound)==round(model.ObjVal)==round(model.ObjVal)
                if frontier:assert sum(additions.values())<=mode
                if mode=='capital_neutral':assert charge(plan,old)==source['cost']
                results.append(dict(mode=mode,rounds=rounds,rows=len(known),extra=sum(additions.values()),groups=additions,capital=charge(plan,old),changed=changed,lower_bound=model.ObjBound,verification=verification,periods=len(target),changes=[(int(site),int(baseline[site]),int(plan[site])) for site in np.flatnonzero(plan!=baseline)]))
                break
            print(city,mode,results[-1]['extra'],results[-1]['capital'],flush=True)
            save(root/'outputs'/f'{city}_pricecheck{tag}.json',results)
        return results


with gp.Env(empty=True) as env:
    env.setParam('OutputFlag',0)
    env.start()
    for city in ['shenzhen','shanghai','chongqing','beijing']:
        for tag in (['_q0','_q2','_q4','_q6'] if city=='shenzhen' else []):
            optimize(city,'observed',env)

