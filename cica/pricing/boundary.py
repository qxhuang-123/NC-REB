from pathlib import Path
import sys,json,time,hashlib,csv,os
from collections import Counter
for name in ['OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS']:
    os.environ[name]='1'
import psutil

root=Path(__file__).resolve().parent
previous=root/'inputs'
mechanism=previous
sys.path.insert(0,str(root.parent/'stress'))
from experiment import case,save,np,CITIES
from projection_decision_validation import pool_from,charge,check_plan
from projection_screen import ProjectionScreen
from reusable_search import ReusableSearch
import oracle
from skyline_index import SkylineIndex
oracle.ContractIndex=SkylineIndex
from batch_planner import BatchOracle,BatchPlanner

def read(path):
    return json.loads(path.read_text(encoding='utf8'))

thresholds={row['city']:int(row['joint_access_threshold']) for row in csv.DictReader((mechanism/'relocatable_policy_thresholds.csv').open(encoding='utf-8-sig')) if row['growth_percent']=='120'}

def benchmark():
    import single_tree
    single_tree.LocalOracle=BatchOracle
    for index,city in enumerate(CITIES):
        access=thresholds[city]-1
        data,target,base,meta=case(city,'shift4',access)
        methods=['CICA-R','BBC-multi']
        if index%2:methods.reverse()
        for method in methods:
            path=root/f'{city}_{method}.json'
            if path.exists():continue
            start=time.perf_counter()
            if method=='CICA-R':
                engine=BatchPlanner(data,base)
                engine.search_type=ReusableSearch
                result,plan=engine.solve(target,data['quotas'],seconds=600-(time.perf_counter()-start))
                result['flows']=engine.oracle.stats['flows']
            else:
                result,plan=single_tree.solve(data,target,base,start+600,root=False)
            elapsed=time.perf_counter()-start
            save(path,dict(**meta,method_name=method,elapsed=elapsed,outcome=result))
            print(city,access,method,result['status'],round(elapsed,3),flush=True)

