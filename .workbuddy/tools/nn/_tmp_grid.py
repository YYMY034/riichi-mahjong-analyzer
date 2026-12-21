import numpy as np, sys
sys.path.insert(0,'.')
from train_heads import build_design_pd, design_d
from train_joint import value_matrix
from train_danger import ridge_pred
from policy_free import load_head, znorm
d=np.load('buffer/real_v4.npz',allow_pickle=True)
F=build_design_pd(d['feats'].astype(float),d['aux'].astype(float),d['ptr'].astype(int))
D=design_d(F,d['ptr'].astype(int))
q=d['q'].astype(float); hz=d['hz'].astype(float); hv=d['hv'].astype(float)
ptr=d['ptr'].astype(int); seed=d['seed'].astype(int); n_dec=len(ptr)-1
M,cols=value_matrix(F,ptr,'ckpt/j1_value.npz','ckpt/j1_danger.npz')
mv=load_head('ckpt/j1_value.npz'); md=load_head('ckpt/j1_danger.npz')
pv=ridge_pred(mv,M[:,cols]); pd=ridge_pred(md,D)
ho=set(np.load('buffer/ab_off80.npz',allow_pickle=True)['seed'].astype(int).tolist())
recs=[]
for i in range(n_dec):
    if int(seed[i]) not in ho: continue
    s,e=ptr[i],ptr[i+1]
    if e-s<2: continue
    if not(np.isfinite(hz[s:e]).all() and np.isfinite(hv[s:e]).all()): continue
    recs.append((s,e,int(seed[i])))
def run(K,lam):
    dq=[];dd=[];dh=[];sd=[]
    for s,e,g in recs:
        qq=q[s:e]; dc=hz[s:e]*hv[s:e]
        b=s+int(np.argmax(qq))
        cand=np.arange(min(K,e-s))
        sc=pv[s:e][cand]-lam*znorm(pd[s:e][cand])
        j=s+int(cand[int(np.argmax(sc))])
        dq.append(q[b]-q[j]); dd.append(dc[b-s]-dc[j-s]); dh.append(hz[j]); sd.append(g)
    return map(np.array,(dq,dd,dh,sd))
bq,bd,bh,_=run(2,0.0)
print('基线 top2 lam=0（当前线上） Q损失 %.4f 放铳 %.4f 点炮率 %.5f'%(bq.mean(),bd.mean(),bh.mean()))
print()
print('%-14s %8s %8s %9s %9s %9s %9s'%('策略','dQ','d放铳','d点炮率','半区1dQ','半区2dQ','半区2d放铳'))
gs=sorted({g for _,_,g in recs}); h=len(gs)//2
best=None
for K in (3,5,99):
    for lam in (2,3,4,6,8,12):
        aq,ad,ah,sd=run(K,lam)
        x=aq-bq; y=ad-bd
        m1=np.array([g in set(gs[:h]) for g in sd]); m2=~m1
        ok=(x.mean()<-1e-4 and y.mean()>=-1e-9 and (ah-bh).mean()<=1e-9
            and x[m1].mean()<0 and x[m2].mean()<0
            and y[m1].mean()>=-1e-9 and y[m2].mean()>=-1e-9)
        tag='top%s lam=%g'%(('全部' if K>90 else K),lam)
        print('%-14s %+8.4f %+8.4f %+9.5f %+9.4f %+9.4f %+9.4f %s'
              %(tag,x.mean(),y.mean(),(ah-bh).mean(),x[m1].mean(),x[m2].mean(),y[m2].mean(),'OK' if ok else ''))
        if ok and (best is None or x.mean()<best[2]): best=(K,lam,x.mean(),y.mean())
print()
if best is not None:
    print('可行：top%s lam=%g  dQ %+0.4f  d放铳 %+0.4f'%(('全部' if best[0]>90 else best[0]),best[1],best[2],best[3]))
else:
    print('仍无可行点')
