"""Run projected antichain cuts and distinguish replanning from irreversible retrofit."""
import argparse
from fractions import Fraction

from recovery import extras
from v13 import CITIES, NEW, contract, np, old, old_plan, prepare, save, solve, tight_quota, write


def run(city, seconds):
    q = tight_quota(city)
    ratio=Fraction(old(city,'growth_joint')['ratio'])
    y20=contract(city.raw,Fraction(6,5))
    left=contract(city.raw,ratio)
    right=contract(city.raw,ratio,right=True)
    objective='total'
    expanded,cells,_=extras(city,right)
    add=[tuple((a,c+(2 if a else 0)) for a,c in NEW)]*len(cells)
    enlarged=city.menus(upgrade=True)+add
    new=old_plan(city,'endpoint_joint')
    fixed_left=np.r_[new,[0]*len(cells)].astype(int)
    args=dict(quota=q,objective=objective,access_price=4,seconds=seconds)
    outputs={}
    for tag,target,base,menus,warm,floor in (
        ('left_current',left,city,city.menus(),new,None),
        ('left_expanded',left,expanded,enlarged,fixed_left,None),
        ('retrofit_right',right,expanded,enlarged,np.r_[new,[4]*len(cells)],fixed_left),
    ):
        record,_=solve(base,target,tag,menus=menus,warm=warm,floor_plan=floor,**args)
        save(city,tag,record)
        outputs[tag]=record
    installed=np.bincount(city.groups,weights=new,minlength=len(q)).astype(int)
    outputs['installed']={'capital':int(city.costs(new,city.menus()).sum()),
                          'extra_access_units':int(np.maximum(0,installed-q).sum())}
    write(city.path/'retrofit.json',outputs)
    if city.name=='chongqing':
        r,_=solve(city,y20,'projected_chongqing',quota=q,mode='Lsep',
                  warm=np.load(city.path/'layers_tight_access_LJ.npy'),seconds=seconds)
        save(city,'projected_chongqing',r)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--city',choices=CITIES,required=True)
    p.add_argument('--seconds',type=int,default=80)
    a=p.parse_args()
    run(prepare(a.city),a.seconds)
