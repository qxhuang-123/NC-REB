from pathlib import Path
import csv,json, numpy as np,matplotlib as mpl,matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Rectangle
from fractions import Fraction
D=(Path(__file__).resolve().parent/'outputs')
D.mkdir(exist_ok=True)
mpl.rcParams.update({'font.family':'DejaVu Sans','pdf.fonttype':42,'font.size':8,'axes.linewidth':.7})
cn=FontProperties(fname='C:/Windows/Fonts/msyh.ttc',size=8.6)
import os
from pathlib import Path
os.chdir(Path(__file__).resolve().parent/'inputs')
data=list(csv.DictReader(open('local_sync.csv',encoding='utf-8-sig')))
archive=list(csv.DictReader(open('投资决策前沿.csv',encoding='utf-8-sig')))
fig,(ax,b)=plt.subplots(1,2,figsize=(7.25,4.28),gridspec_kw={'width_ratios':[1.27,1]})
fig.subplots_adjust(left=.197,right=.97,top=.87,bottom=.16,wspace=.32)
ink='#223B52';teal='#26877F';red='#C85566';blue='#2E5A88'
ax.set(xlim=(0,7),ylim=(-.6,12.1),xticks=range(8),yticks=[])
ax.spines[['left','top','right']].set_visible(False)
ax.set_xlabel('接入单价  p',fontproperties=cn)
out=[]
for i,row in enumerate(data):
 c,l=row['city'],row['level']
 t={'observed':'tight'}.get(l,l)
 res=json.loads(Path(c+'_pricecheck_'+t+'.json').read_text('utf8'))
 pts=sorted(set((x['extra'],x['capital']) for x in res if x['mode'] in ['cost','min']))
 old=sorted((int(x['added_access']),int(x['capital'])) for x in archive if x['city']==c and x['level']==l)
 assert (pts[0],pts[-1])==(old[0],old[-1])
 if len(old)==3:pts=old
 pp=[float(Fraction(a[1]-b1[1],b1[0]-a[0])) for a,b1 in zip(pts,pts[1:])][::-1]
 assert pp==sorted(pp)
 y=11.35-i-.27*(i//3)
 if i%3==1:ax.text(-1.49,y,['深圳','北京','上海','重庆'][i//3],fontproperties=cn,ha='center',va='center',color=ink)
 ax.text(-.22,y,['原始','4×','16×'][i%3],fontproperties=cn,ha='right',va='center',color=ink)
 for j,((r,k),left,right) in enumerate(zip(pts[::-1],[0]+pp,pp+[7])):
  color={1:'#D9EAE7',2:'#ADDBD4',3:'#78B9B4',4:'#437E94',5:'#2E5A88',8:'#233F62'}[r]
  ax.add_patch(Rectangle((left,y-.405),right-left,.81,fc=color))
  ax.text((left+right)/2,y,str(r),ha='center',va='center',color='white' if r>=4 else '#102D42',weight='bold')
  out.append(dict(**row,quota=[49,74,66,74][i//3],R=r,K=k,price_from=left,price_to=right if right<7 else 'inf'))
 for p in pp:ax.plot(p,y,'o',ms=3.6,mfc='white',mec=red,mew=1.1)
with open(D/'frontier.csv','w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=out[0]);w.writeheader();w.writerows(out)
x=np.linspace(0,7,701)
for r,k,col,ls in [(5,6033,blue,'--'),(4,6035,teal,'-.'),(3,6040,red,':')]:
 b.plot(x,k+r*x-6033,color=col,ls=ls,lw=1.45,label=f'{r}   /   {k:,}')
b.plot(x,np.minimum.reduce([5*x,2+4*x,7+3*x]),color=ink,lw=2.1)
for u,v in [(2,10),(5,22)]:
 b.vlines(u,0,v,color='#96A7AD',lw=.7,ls='--');b.plot(u,v,'o',mfc='white',mec=ink,ms=5)
b.plot([3.5,3.5],[16,17.5],color=red,lw=1.4,marker='_',ms=6)
b.annotate('1.5',(3.5,16.75),xytext=(4.45,10),arrowprops=dict(arrowstyle='-',color=red,lw=.8),color=red)
b.spines[['top','right']].set_visible(False)
b.set(xlim=(0,7),ylim=(0,36),xticks=range(8),yticks=range(0,36,5))
b.legend(frameon=False,loc='upper left',fontsize=7,title='R   /   K',title_fontsize=7)
b.set_xlabel('接入单价  p',fontproperties=cn);b.set_ylabel('总支出相对 6,033 的增量',fontproperties=cn)
for a,n in zip([ax,b],['(a)  四城最优补额','(b)  重庆四倍合同']):
 a.text(0,1.055,n,transform=a.transAxes,fontproperties=cn,color=ink)
for ext in ['pdf','png','svg']:fig.savefig(D/('pricing.'+ext),dpi=360)
fig.savefig(D/'view.png',dpi=125)


