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
js=[0.17376457977690352,-1.4160619453427168,-0.42971948220433487,-1.313858687934491,0.1087242063408563,-0.48130116034488335,-0.0882065871548393,-0.5664037385223981,1.4348537834757051,0.20517619186016878,1.741468882185121,-0.12962533242754581,0.6341286602631593,0.04717134878280593,0.009056872629613513,0.015561609934607331]
for i,a in enumerate(arms):
 q[armidx(a)]=js[i*7:i*7+7];fingers(a,js[14+i])
update()
ii=armidx("left");j=q[ii].copy()
for k in [[0.11,-1.537,-0.556,-1.21,-0.009,-0.454,0.074]]:
 for v in np.linspace(j,k,7):
  q[ii]=v;update()
  print(tip("left").translation,min((round(1000*dist(l,r)),l,r) for l in links["left"] for r in links["right"]),flush=True)
 j=k
