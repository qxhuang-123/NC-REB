"""Safe signed projection-row look-ahead for the existing exact component DP.

Rows are sums of disjoint-original spatial requirements, with partition resource
upper bounds substituted. Partial states are rejected only using an optimistic
remaining-new contribution bound. The original DP state key is unchanged.
"""
from collections import Counter,defaultdict
from itertools import combinations
from time import perf_counter
from pathlib import Path
import sys
REPO=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(REPO/'code'))
from projection_native import ComponentSearch,components,block_order

class ProjectionRows:
    def __init__(self,requirements,groups,quota,n,stats,maximum=48):
        self.groups=groups;self.quota=quota//2;self.n=n;self.stats=stats;self.rows=[]
        self.all_new={j for req in requirements for j in req.row.new}
        by_group=defaultdict(list)
        for i,req in enumerate(requirements):
            for g in req.row.original_by_group:by_group[g].append(i)
        unique={};sources=[]
        for g,indices in sorted(by_group.items()):
            # A deterministic bounded antichain pool; never assert it is complete.
            indices=sorted(indices,key=lambda i:(-requirements[i].half,requirements[i].row.cells))
            for i,j in combinations(indices[:18],2):
                if not requirements[i].row.original & requirements[j].row.original:
                    sources.append(((i,j),frozenset([g])))
            family=[];used=set()
            for i in indices:
                A=requirements[i].row.original
                if A and not A&used:
                    family.append(i);used.update(A)
                    if len(family)>=2:sources.append((tuple(family),frozenset([g])))
                    if len(family)>=8:break
        for indices,H in sources:
            chosen=[requirements[i] for i in indices]
            U=set().union(*(req.row.original for req in chosen))
            rhs=sum(req.half for req in chosen)-sum(int(self.quota[g]) for g in H)-2*sum(groups[j] not in H for j in U)
            coef=Counter(j for req in chosen for j in req.row.new)
            for j in self.all_new:
                if groups[j] in H:coef[j]-=1
            coef={j:int(a) for j,a in coef.items() if a}
            key=tuple(sorted(coef.items())),int(rhs)
            if key not in unique:
                unique[key]=True;self.rows.append((coef,int(rhs),dict(cells=[list(req.row.cells) for req in chosen],groups=sorted(H))))
        # Prioritize rows with smaller all-new optimistic slack. This affects order only.
        self.rows.sort(key=lambda row:(sum(max(0,a)*4 for a in row[0].values())-row[1],len(row[0]),tuple(sorted(row[0].items()))))
        self.rows=self.rows[:maximum]
        stats['projection_rows_generated']+=len(self.rows)

    def prepare_remaining(self,remaining,menus):
        self.active_rows=[]
        for coef,rhs,evidence in self.rows:
            by_group=defaultdict(list)
            for j,a in coef.items():
                if a>0 and j in remaining:
                    by_group[int(self.groups[j])].append((a,menus[j][-1][0]))
            upper=0
            for group,items in by_group.items():
                # Ignore already committed resource use: a safe but looser bound.
                free=int(self.quota[group])
                for weight,capacity in sorted(items,reverse=True):
                    take=min(free,capacity);upper+=weight*take;free-=take
                    if not free:break
            lower=sum(a*menus[j][-1][0] for j,a in coef.items() if a<0 and j not in remaining)
            if lower+upper<rhs:self.active_rows.append((coef,rhs,evidence,upper))
            else:self.stats['projection_stage_rows_skipped']+=1
        self.stats['projection_stage_rows_active']+=len(self.active_rows)

    def possible(self,plan):
        if not self.active_rows:return True
        self.stats['projection_state_checks']+=1
        selected={j:cap//2 for j,cap in plan if j>=self.n}
        for coef,rhs,evidence,upper in self.active_rows:
            left=sum(coef.get(j,0)*cap for j,cap in selected.items())
            if left+upper<rhs:
                self.stats['projection_states_pruned']+=1
                self.last_witness=dict(**evidence,rhs=rhs,selected_lhs=left,optimistic_remaining=upper,
                    coefficients={str(j):a for j,a in coef.items()})
                return False
        return True

class InstrumentedSearch(ComponentSearch):
    mode='off'
    last_instance=None
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        type(self).last_instance=self
        self.last_projection_evidence=None
    def solve(self,requirements,groups,quota):
        tick=perf_counter()
        projector=None
        if self.mode!='off':projector=ProjectionRows(requirements,groups,quota,self.original_count,self.stats)
        self.stats['projection_preparation_seconds']+=perf_counter()-tick
        price=0;investments=[];sizes=[]
        for rows,by_block,site_rows,block_limit,menus in components(requirements,groups,quota,self.original_count):
            sizes.append((len(rows),sum(map(len,by_block.values()))))
            demand=tuple(requirements[i].half for i in rows);coordinates={i:k for k,i in enumerate(rows)}
            combined={(0,)*len(rows):(0,())}
            future={j for sites in by_block.values() for j in sites if j>=self.original_count}
            # Rows outside this investment component are left entirely optimistic.
            block_sites={s for ss in by_block.values() for s in ss}
            outside=(projector.all_new-block_sites) if projector else set()
            for block,retired in block_order(by_block,site_rows,coordinates):
                local=self.group_frontier(by_block[block],site_rows,coordinates,demand,block_limit[block],menus)
                future.difference_update(by_block[block]);updated={};remaining=future|outside
                if projector is not None:
                    t=perf_counter();projector.prepare_remaining(remaining,menus)
                    self.stats['projection_preparation_seconds']+=perf_counter()-t
                for coverage,(cost,plan) in combined.items():
                    self.check(len(updated))
                    for index,(addition,(fee,extra)) in enumerate(local.items()):
                        self.stats['dp_merge_trials']+=1
                        if index%1024==0:self.check(len(updated))
                        reached=tuple(min(cap,left+right) for cap,left,right in zip(demand,coverage,addition))
                        if any(reached[r]<demand[r] for r in retired):continue
                        new_plan=plan+extra
                        active=projector is not None and (self.mode=='always' or len(updated)>=64 or len(combined)>=64)
                        if active:
                            t=perf_counter()
                            ok=projector.possible(new_plan)
                            self.stats['projection_check_seconds']+=perf_counter()-t
                            if not ok:
                                self.last_projection_evidence=projector.last_witness
                                continue
                        previous=updated.get(reached)
                        if previous is None or cost+fee<previous[0]:updated[reached]=cost+fee,new_plan
                self.check(len(updated));self.stats['dp_states_retained']+=len(updated);combined=updated
            if demand not in combined:return None,None,sizes
            cost,plan=combined[demand];price+=cost;investments.extend(plan)
        return price,investments,sizes

class AlwaysSearch(InstrumentedSearch):mode='always'
class AdaptiveSearch(InstrumentedSearch):mode='adaptive'
