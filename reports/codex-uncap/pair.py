from tube_check import *
for a in arms:
 fingers(a,.018)
def solve_side(a,angle,h,init=None):
 ii=armidx(a);lo=model.lowerPositionLimit[ii]+.025;hi=model.upperPositionLimit[ii]-.025
 v=np.array([np.sin(angle),-np.cos(angle),0.])
 c=np.array([-.03,-.415,h])
 def err(j):
  q[ii]=j;update();t=tip(a);R=t.rotation
  return np.r_[t.translation-R[:,2]*.011-c,.12*R[2,0],.12*(R[:,2]-v)]
 seeds=[init] if init is not None else np.random.default_rng(9).uniform(lo,hi,(6,7))
 r=min([least_squares(err,j,bounds=(lo,hi),max_nfev=65) for j in seeds],key=lambda r:r.cost)
 return np.linalg.norm(err(r.x)),r.x
for body,cap,s in [('right','left',1),('left','right',-1)]:
 for angle in [.6,.9,1.2]:
  e,b=solve_side(body,s*angle,.533)
  p=shape(body);near=p[(abs(p[:,1]+.415)<.039)&(p[:,0]>-.17)&(p[:,0]<.04)]
  print(body,angle,'fit',round(e,4),'min height near rack',near[:,2].min() if len(near) else None)
  for h in [.533,.66]:
   e,b=solve_side(body,s*angle,h,b);p=shape(body)
   k=None
   for ang in [-s*angle-.25,-s*angle,-s*angle+.25]:
    f,k=solve_side(cap,ang,h+.048,k)
    print(h,round(ang,2),'fit mm',round(1000*e),round(1000*f),'closest sample mm',round(1000*min(cKDTree(p).query(shape(cap))[0])))
