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
from scipy.optimize import linprog
def overlap():
 def hulls(a):
  return {n:ConvexHull(p@frame(n).rotation.T+frame(n).translation).equations for n,p in surfs[a].items()}
 l,r=hulls('left'),hulls('right')
 for n,x in l.items():
  for m,y in r.items():
   g=np.vstack([x,y])
   z=linprog([0,0,0,-1],np.c_[g[:,:3],np.ones(len(g))],-g[:,3],bounds=[(None,None)]*4)
   if z.success and z.x[3]>0: print('overlap',n,m,round(z.x[3]*1000,2))
for s in [1,-1]:
 solve_side('right',.6,.533 if s==1 else .581)
 solve_side('left',-.6,.581 if s==1 else .533)
 overlap()
for a in arms:
 ii=armidx(a);lo=model.lowerPositionLimit[ii]+.02;hi=model.upperPositionLimit[ii]-.02
 for y in [-.415,-.35,-.30,-.25]:
  c=np.array([0.,y,.706])
  def err(j):
   q[ii]=j;update();t=tip(a);R=t.rotation
   return np.r_[t.translation-R[:,2]*.01-c,.12*(R[:,2]+[0,0,1])]
  r=min([least_squares(err,j,bounds=(lo,hi),max_nfev=100) for j in np.random.default_rng(12).uniform(lo,hi,(16,7))],key=lambda r:r.cost)
  print(a,y,err(r.x),r.x)
