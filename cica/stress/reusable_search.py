"""Exact reuse of unchanged finite investment components across CICA rounds."""
from collections import OrderedDict
from time import perf_counter
from experiment import REPO
from projection_native import ComponentSearch,components,block_order

class ReusableSearch(ComponentSearch):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.memo=OrderedDict();self.memo_limit=4096
    def solve(self,requirements,groups,quota):
        total=0;engineering=[];sizes=[]
        for rows,by_block,site_rows,block_limit,menus in components(requirements,groups,quota,self.original_count):
            self.check(0);sizes.append((len(rows),sum(map(len,by_block.values()))))
            # Capacities/base effects are fully represented by each finite RHS.
            # Include all structural data that can change legal completions.
            sites=sorted(j for ss in by_block.values() for j in ss)
            key=(tuple((tuple(sorted(requirements[i].row.original|requirements[i].row.new)),int(requirements[i].half)) for i in rows),
                 tuple((j,int(groups[j]),tuple(menus[j])) for j in sites),
                 tuple((g,int(quota[g])//2) for g in sorted({int(groups[j]) for j in sites})))
            if key in self.memo:
                self.stats['component_solution_cache_hits']+=1
                cost,plan=self.memo.pop(key);self.memo[key]=cost,plan
                if plan is None:return None,None,sizes
                total+=cost;engineering.extend(plan);continue
            self.stats['component_solution_cache_misses']+=1
            demand=tuple(requirements[i].half for i in rows)
            coordinates={i:k for k,i in enumerate(rows)}
            combined={(0,)*len(rows):(0,())}
            for block,retired in block_order(by_block,site_rows,coordinates):
                local=self.group_frontier(by_block[block],site_rows,coordinates,demand,block_limit[block],menus)
                updated={}
                for coverage,(cost,plan) in combined.items():
                    self.check(len(updated))
                    for index,(addition,(fee,extra)) in enumerate(local.items()):
                        self.stats['dp_merge_trials']+=1
                        if index%1024==0:self.check(len(updated))
                        reached=tuple(min(cap,left+right) for cap,left,right in zip(demand,coverage,addition))
                        if any(reached[r]<demand[r] for r in retired):continue
                        previous=updated.get(reached)
                        if previous is None or cost+fee<previous[0]:updated[reached]=cost+fee,plan+extra
                self.check(len(updated));self.stats['dp_states_retained']+=len(updated);combined=updated
            cost,plan=combined.get(demand,(None,None))
            self.memo[key]=cost,plan
            while len(self.memo)>self.memo_limit:self.memo.popitem(last=False);self.stats['component_cache_evictions']+=1
            if plan is None:return None,None,sizes
            total+=cost;engineering.extend(plan)
        return total,engineering,sizes
