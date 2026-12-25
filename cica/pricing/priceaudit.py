import os
from pathlib import Path
os.chdir(Path(__file__).resolve().parent/'inputs')
from pathlib import Path
import json,csv,shutil
P=Path('../outputs');P.mkdir(exist_ok=True)
rows=[]
for r in csv.DictReader(open('local_sync.csv',encoding='utf8')):
 c=r['city'];l=r['level']
 tags=['tight','direct'] if l=='observed' else [l]
 if c=='chongqing' and l=='shift4':tags+=['p35','p2','p5']
 for t in tags:
  f=Path(c+'_pricecheck_'+t+'.json')
  for x in json.loads(f.read_text('utf-8-sig')):
   m=x['mode'];k=x['capital'];u=x['extra'];v=x.get('lower_bound')
   if t=='tight' and m=='price':continue
   if m=='cost':a,b=100000,1
   elif m=='min':a,b=1,1000000
   elif t in ['p35','p2','p5']:a,b=2,dict(p35=7,p2=4,p5=10)[t]
   elif m=='p5':a,b=2,10
   elif m=='p2':a,b=2,4
   else:a,b={'shenzhen':(2,5),'beijing':(1,1),'shanghai':(1,2),'chongqing':(1,5)}[c]
   assert abs(v-a*k-b*u)<1e-5 and x['periods']==int(r['periods']) and 'fresh' in x['verification'],(c,t,m,k,u,v)
   rows.append([c,l,m,a,b,k,u,v,x['periods'],x['rounds'],f.name])
  pass
with open(P/'certificates.csv','w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f);w.writerow(['city','level','mode','K_weight','R_weight','K','R','bound','periods','rounds','file']);w.writerows(rows)
print(len(rows))
