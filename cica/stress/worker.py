import argparse,sys,hashlib
from time import perf_counter
from experiment import REPO,save,case,np
import oracle
from skyline_index import SkylineIndex
oracle.ContractIndex=SkylineIndex
from batch_planner import BatchPlanner,BatchOracle
from projection_decision_validation import check_plan
from reusable_search import ReusableSearch

def run(a):
    folder=REPO/'outputs'/'stress'/f'{a.city}_{a.level}_{a.access}_{a.growth}_{a.method}_{a.replica}';folder.mkdir(parents=True,exist_ok=True)
    if (folder/'result.json').exists():raise FileExistsError(folder)
    tick=perf_counter();data,target,base,meta=case(a.city,a.level,a.access,a.growth);prepared=perf_counter()
    record=dict(**meta,method=a.method,replica=a.replica,input_generation_seconds=prepared-tick,budget_seconds=a.seconds,
        initial_pool='positive singleton spatial requirements; no archived solution or supports',cold_start=True,threads=1,optimizer_seed=0,
        contract_index='exact coordinate-dominance bitsets, shared by all compared methods')
    save(folder/'started.json',record);deadline=prepared+a.seconds;plan=None
    if a.method in ['CICA-B','CICA-R']:
        engine=BatchPlanner(data,base)
        if a.method=='CICA-R':engine.search_type=ReusableSearch
        result,plan=engine.solve(target,data['quotas'],seconds=max(.01,deadline-perf_counter()))
        result.update(operating_oracle=engine.oracle.stats,generated_rows=len(engine.pool),
            finite_supports=[list(s) for s,n in engine.pool])
    else:
        import single_tree
        single_tree.LocalOracle=BatchOracle
        result,plan=single_tree.solve(data,target,base,deadline,root=False)
    solved=perf_counter();record.update(result);record['method']=a.method
    record['build_and_search_seconds']=solved-prepared
    save(folder/'search_outcome_before_verification.json',record)
    if plan is not None:np.save(folder/'candidate_before_verification.npy',plan)
    if plan is not None:
        verification=check_plan(data,target,data['quotas'],plan)
        assert verification['service_feasible'] and verification['shared_access_feasible']
        assert verification['capital']==record['cost']
        n=len(data['cap']);assert np.isin(plan[:n],[0,2,4]).all() and np.isin(plan[n:],[0,4,8]).all()
        record['original_graph_validation']=verification
        record['plan_sha256']=hashlib.sha256(plan.tobytes()).hexdigest();np.save(folder/'plan.npy',plan)
    end=perf_counter();record.update(verification_seconds=end-solved,total_seconds=end-prepared,
        end_to_end_seconds=end-tick,optimization_backends_imported=sorted({'gurobipy','highspy','scipy.optimize'}.intersection(sys.modules)))
    if a.method.startswith('CICA'):assert not record['optimization_backends_imported']
    save(folder/'result.json',record)
    print(folder.name,record['status'],record.get('cost'),round(record['total_seconds'],3),record.get('search',{}),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--city',choices=['shenzhen','beijing','shanghai','chongqing'],required=True);p.add_argument('--level',choices=['observed','shift4','shift16','shift64'],required=True)
    p.add_argument('--access',type=int,required=True);p.add_argument('--growth',type=int,default=120)
    p.add_argument('--method',choices=['CICA-R','CICA-B','BBC-multi'],default='CICA-R');p.add_argument('--replica',type=int,default=1)
    p.add_argument('--seconds',type=float,default=600);
    run(p.parse_args())
