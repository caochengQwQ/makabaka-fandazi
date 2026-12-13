from tube_check import *
for a in arms:
 fingers(a,.018)
def solve_side(a,angle,h,init=None):
 ii=armidx(a);lo=model.lowerPositionLimit[ii]+.025;hi=model.upperPositionLimit[ii]-.025
 v=np.array([np.sin(angle),-np.cos(angle),0.])
 c=np.array([0.,-.25,h])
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
for a,b,j in [('left','right',[.4902,1.5808,.5312,-1.7743,.7318,-.6479,-.7473]),('right','left',[.3581,-1.8999,-.2642,1.7723,.7547,-.6297,-.7639])]:
 e,_=solve_side(b,.8 if b=='right' else -.8,.658)
 ii=armidx(a);lo=model.lowerPositionLimit[ii]+.01;hi=model.upperPositionLimit[ii]-.01
 q[ii]=j;update();R0=tip(a).rotation.copy()
 print('body',b,e,'top',a)
 for ang in [0,.25,.5,-.25,-.5]:
  R=Rotation.from_rotvec([0,0,ang]).as_matrix()@R0
  def err(x):
   q[ii]=x;update();t=tip(a)
   return np.r_[t.translation-.01*t.rotation[:,2]-[0,-.25,.706],.1*(t.rotation-R).flatten()]
  r=least_squares(err,j,bounds=(lo,hi),max_nfev=200)
  print(ang,'position residual mm',round(1000*np.linalg.norm(err(r.x)[:3]),1),'tilt deg',round(np.degrees(np.arccos(-tip(a).rotation[2,2])),1),'elbow',frame(a+'_elbow_pitch_link').translation,'min sample mm',round(1000*min(cKDTree(shape(a)).query(shape(b))[0])))
  overlap()
