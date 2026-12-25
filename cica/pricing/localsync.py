from decisions import *
import csv,gc
(root/'outputs').mkdir(exist_ok=True)
with open(root/'outputs'/'local_sync.csv','w',newline='') as f:
 w=csv.writer(f);w.writerow(['city','level','periods','city_peak','sum_peaks','group_peaks','coincidence','increased_groups','groups','demand_hash'])
 for c in CITIES:
  for level in ['observed','shift4','shift16']:
   d,t,b,m=case(c,level,100)
   g=d['groups'][len(d['cap']):]
   assert len(g)==t.shape[1]
   v=np.array([t[:,g==h].sum(1).max() for h in np.unique(g)])
   if level=='observed':orig=v
   assert (v>=orig).all()
   w.writerow([c,level,len(t),t.sum(1).max(),t.max(0).sum(),v.sum(),v.sum()/t.max(0).sum(),int((v>orig).sum()),len(v),m['demand_sha256']]);f.flush()
   del t,d;gc.collect()
