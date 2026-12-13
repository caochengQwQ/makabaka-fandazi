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
import coal
loader=coal.MeshLoader()
def load(n):
 f=base/f'lite_motor_controller/lite_description/meshes/{n}_visual.stl'
 if not f.exists():f=f.with_name(n+'.STL')
 return loader.load(str(f))
links={a:list(surfs[a])+[a+'_elbow_pitch_link'] for a in arms}
models={n:load(n) for n in links['left']+links['right']+['head_camera_link']}
def tf(n):
 t=frame(n)
 return coal.Transform3s(t.rotation,t.translation)
def dist(n,m):
 return coal.distance(models[n],tf(n),models[m],tf(m),coal.DistanceRequest(),coal.DistanceResult())
def overlap():
 print('pair',min((round(1000*dist(l,r),1),l,r) for l in links['left'] for r in links['right']),'head',min((round(1000*dist(l,'head_camera_link'),1),l) for l in links['left']+links['right']),flush=True)
for a,b,j in [('left','right',[.4902,1.5808,.5312,-1.7743,.7318,-.6479,-.7473]),('right','left',[.3581,-1.8999,-.2642,1.7723,.7547,-.6297,-.7639])]:
 e,_=solve_side(b,.8 if b=='right' else -.8,.616)
 ii=armidx(a);lo=model.lowerPositionLimit[ii]+.01;hi=model.upperPositionLimit[ii]-.01
 q[ii]=j;update();R0=tip(a).rotation.copy()
 print('body',b,e,'top',a)
 for ang in [0,.25,.5]:
  R=Rotation.from_rotvec([0,0,ang]).as_matrix()@R0
  def err(x):
   q[ii]=x;update();t=tip(a)
   return np.r_[t.translation-.01*t.rotation[:,2]-[0,-.25,.706],.1*(t.rotation-R).flatten()]
  r=least_squares(err,j,bounds=(lo,hi),max_nfev=200)
  print(ang,'position residual mm',round(1000*np.linalg.norm(err(r.x)[:3]),1),'tilt deg',round(np.degrees(np.arccos(-tip(a).rotation[2,2])),1),'elbow',frame(a+'_elbow_pitch_link').translation,'min sample mm',round(1000*min(cKDTree(shape(a)).query(shape(b))[0])))
  overlap()
