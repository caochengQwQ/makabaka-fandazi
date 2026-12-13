"""Offline feasibility only. No robot communication."""
from eggplant_ik import *
from scipy.spatial import cKDTree, ConvexHull
def cloud(a,n):
 v=mesh(n)
 return v[ConvexHull(v).vertices]
surfs={}
for a in arms:
 surfs[a]={}
 for s in ('wrist_pitch','wrist_roll' if a=='left' else 'wrist_roll_motor','wrist_yaw_motor','gripper_finger_left','gripper_finger_right'):
  key=a+'_'+s+'_link'
  surfs[a][key]=cloud(a,key)
def shape(a):
 return np.vstack([p@frame(n).rotation.T+frame(n).translation for n,p in surfs[a].items()])
def solve(a,c,axis,roll=0.0,tilt=.34,seed=None):
 sign=1 if a=='left' else -1
 z=np.array([0.,0.,1.])
 across=np.cross(z,axis)
 u=Rotation.from_rotvec(axis*roll).apply(across)
 v=Rotation.from_rotvec(axis*roll).apply(-z*np.cos(tilt)-sign*axis*np.sin(tilt))
 ii=armidx(a)
 lo=model.lowerPositionLimit[ii]+.045
 hi=model.upperPositionLimit[ii]-.045
 def one(x0,flip):
  def err(j):
   q[ii]=j;update();t=tip(a)
   return np.r_[t.translation-.009*t.rotation[:,2]-c,.08*(t.rotation[:,0]-flip*u),.06*(t.rotation[:,2]-v),.0005*(j-x0)]
  r=least_squares(err,np.clip(x0,lo,hi),bounds=(lo,hi),max_nfev=100)
  return np.linalg.norm(r.fun),r.x
 seeds=[seed] if seed is not None else [[-.94,-1.12*sign,y,-.93*sign,0.,0.,-.61*sign] for y in (-1.35,.0,1.35)]
 return min((one(np.array(s),flip) for s in seeds for flip in (-1,1)),key=lambda x:x[0])
def check(cs,table):
 axis=np.array(cs[0])-cs[1];axis[2]=0;axis/=np.linalg.norm(axis)
 for a,c in zip(arms,cs):
  fingers(a,.032)
  err,j=solve(a,c,axis)
  q[armidx(a)]=j;update()
  t=tip(a);dist=np.linalg.norm(t.translation-.009*t.rotation[:,2]-c)
  print(a,'target',c,'fit mm',round(dist*1000,2),'axis error deg',round(np.degrees(np.arcsin(abs(axis@t.rotation[:,0]))),1),'min table margin mm',round(1000*(shape(a)[:,2].min()-table),2),j)
 print('arm mesh closest sample mm',round(1000*min(cKDTree(shape('left')).query(shape('right'))[0]),1))
if __name__=='__main__':
 for y in [-.34,-.38,-.41]:
  check([[.065,y,.462],[-.06,y,.462]],.445)
