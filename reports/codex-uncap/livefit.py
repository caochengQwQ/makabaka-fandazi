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
q[armidx('right')]=[-0.5038921137126634,1.4893117633713013,0.25196403374229936,1.6601654192424007,-0.12425623581812095,0.6191718911369016,0.03566614176260849]
fingers('right',.0156);fingers('left',.020);update()
c=tip('right').translation-.011*tip('right').rotation[:,2]+[0,0,.032]
print(c)
ii=armidx('left');lo=model.lowerPositionLimit[ii]+.025;hi=model.upperPositionLimit[ii]-.025
for angle in [0,.4,.8,1.15,1.57]:
 for az in ([0] if not angle else [.7,1.2]):
  v=np.array([-np.sin(angle)*np.sin(az),-np.sin(angle)*np.cos(az),-np.cos(angle)])
  def cost(x):
   q[ii]=x;update();t=tip('left')
   return np.r_[t.translation-.008*t.rotation[:,2]-c,.1*(t.rotation[:,2]-v),.12*t.rotation[2,0]]
  r=min([least_squares(cost,j,bounds=(lo,hi),max_nfev=80) for j in np.random.default_rng(9).uniform(lo,hi,(8,7))],key=lambda r:r.cost)
  print(angle,az,round(1000*np.linalg.norm(cost(r.x)[:3]),1),tip('left').rotation[:,2],r.x)
  overlap()
