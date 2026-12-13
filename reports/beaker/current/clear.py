from tube_check import *
a='left';ii=armidx(a)
rng=np.random.default_rng(508)
lo=model.lowerPositionLimit[ii]+.033;hi=model.upperPositionLimit[ii]-.033
fingers(a,.015)
q[ii]=[-.5283,-1.166,-.9721,-.9751,1.2277,.2036,.5135];update()
t=tip(a);vec=t.rotation.T@np.array([-.018,.99984,0])
p0=t.translation-.005*t.rotation[:,2]
print('pick center, axis',p0,vec)
local=(shape(a)-t.translation)@t.rotation
for xy in [[-.175,-.401],[-.105,-.405],[-.04,-.414],[.0,-.402]]:
 seed=q[ii].copy()
 for z in [.635,.58,.55]:
  def err(j):
   q[ii]=j;update();t=tip(a);p=local@t.rotation.T+t.translation
   return np.r_[t.translation-.005*t.rotation[:,2]-[*xy,z],.115*(t.rotation@vec-[0,0,1]),np.minimum(0,np.maximum(p[:,2]-.53,np.linalg.norm(p[:,:2]-xy,axis=1)-.061)).min()*2]
  samples=[]
  for j in [seed]+[rng.uniform(lo,hi) for _ in range(6)]:
   r=least_squares(err,j,bounds=(lo,hi),max_nfev=85)
   e=err(r.x);samples.append((np.linalg.norm(e),r.x))
  cost,seed=min(samples,key=lambda r:r[0])
  e=err(seed)
  print(xy,z,'mm,deg,clearance deficit mm',np.round([np.linalg.norm(e[:3])*1000,np.linalg.norm(e[3:6])/.115*57,e[-1]*500],1),flush=True)
