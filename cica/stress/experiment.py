"""Fixed-geometry, empirically derived temporal stress cases; source files untouched."""
from pathlib import Path
import sys,json,hashlib
from time import perf_counter
import numpy as np
ROOT=Path(__file__).resolve().parent
REPO=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(REPO/'code'))
from exact_fourcity_inputs import inputs,CITIES

def save(p,obj):
    p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_suffix('.tmp');t.write_text(json.dumps(obj,ensure_ascii=False,indent=2,default=lambda x:x.item() if isinstance(x,np.generic) else str(x))+'\n',encoding='utf8');t.replace(p)

def case(city,level,access,growth=120):
    d,raw,base,meta=inputs(city)
    multiplier={'observed':1,'shift4':4,'shift16':16,'shift64':64}[level]
    seed=2026121207+list(CITIES).index(city)
    rng=np.random.default_rng(seed)
    T,I=raw.shape
    blocks=[raw]
    # Independent circular time shifts by cell: each replicate preserves every
    # cell's full empirical histogram and sequence, but changes spatial synchrony.
    # Prefix nesting is exact because one seeded stream generates all levels.
    offsets=[]
    for k in range(1,multiplier):
        shifts=rng.integers(0,T,size=I)
        shifted=raw[(np.arange(T)[:,None]+shifts[None,:])%T,np.arange(I)[None,:]]
        blocks.append(shifted);offsets.append(shifts)
    generated=np.vstack(blocks)
    assert np.array_equal(generated.max(axis=0),raw.max(axis=0))
    assert np.array_equal(generated.sum(axis=0),multiplier*raw.sum(axis=0))
    target=(generated*growth+99)//100
    data=dict(d,quotas=d['quotas']*access//100)
    meta.update(city=city,level=level,scenario_kind='observed' if multiplier==1 else 'empirical_marginal_preserving_circular_shift_stress',
        seed=seed,temporal_multiplier=multiplier,periods=len(target),original_periods=T,
        radius_m=800,access_percent=access,growth_percent=growth,
        demand_sha256=hashlib.sha256(target.tobytes()).hexdigest(),
        offsets_sha256=None if not offsets else hashlib.sha256(np.asarray(offsets).tobytes()).hexdigest(),
        per_cell_maximum_preserved=True,per_cell_histogram_preserved_per_replica=True,
        explicit_flow_equivalent=len(target)*sum(map(len,data['edges'])),
        interpretation='synthetic synchrony stress on real city geometry, not observed annual data; cannot assert realistic spatial correlations')
    return data,target,base,meta
