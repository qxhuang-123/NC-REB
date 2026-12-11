"""Read the frozen Shenzhen service graph with no integer solver dependency."""
import hashlib
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
FROZEN=ROOT/'data/inputs'
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from scipy.spatial import cKDTree

SHA='690afdf4ee1635a461aa70ccb9d0180a4f818e84387baa4e6f6bc248047931a2'
ACCESS=(200,175,150,125,100,75,50)


def inputs():
    path=FROZEN/'shenzhen.npz'
    assert hashlib.sha256(path.read_bytes()).hexdigest()==SHA
    with np.load(path,allow_pickle=False) as n:
        dates=n['times'].astype('datetime64[D]'); days=np.unique(dates)
        mask=dates<days[int(.7*len(days))]
        raw=n['demand'][mask].astype(int)
        existing=n['coordinates_m']
        cell=(n['cell_keys']+.5)*500
        base=n['baseline_capacity'][mask].max(axis=0).astype(int)
        pos=np.vstack([existing,cell])
    _,group=np.unique(np.floor(pos/2000).astype(int),axis=0,return_inverse=True)
    b=np.r_[base,np.zeros(len(cell),dtype=int)]
    quota=np.maximum(8,(np.bincount(group,weights=b).astype(int)+1)//2)
    edge=cKDTree(pos).query_ball_point(cell,800,return_sorted=True).tolist()
    assert (len(raw),len(base),len(cell),sum(map(len,edge)))==(525,2395,1475,14514)
    return dict(cap=base,groups=group,quotas=quota,edges=edge),raw,b
