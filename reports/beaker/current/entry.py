exec(open('reports/beaker/current/clear.py').read().split('for xy in')[0])
from scipy.spatial.transform import Rotation
start=q[ii].copy()
tilt=Rotation.from_rotvec(np.cross(axis:=(t.rotation@vec),[0.,0.,1.])*1.571)
import json
d=json.loads(next(l for l in open('reports/beaker/current/fresh.log') if l.startswith('get_joint_state True')).split(' ',2)[2])['joints']
for b in arms:
 q[armidx(b)]=[d[b+k]['position'] for k in names]
 n=b+'_elbow_pitch_link';surfs[b][n]=cloud(b,n)
update()
home=q[ii].copy()
other=cKDTree(shape('right'))
def route(seed,inter,ang):
 steps=[[.071,-.38,.515,0],[.071,-.37,.56,.22],[*inter,.60,.75],[-.175,-.401,.64,1],[-.175,-.401,.59,1]]
 initial=np.r_[p0,0.];margins=[];res=[]
 for dest in steps:
  for w in np.linspace(initial,dest,18)[1:]:
   aim=Rotation.from_euler("z",ang*np.sin(np.pi*w[3])).apply(Rotation.from_rotvec(tilt.as_rotvec()*w[3]).apply(axis))
   def err(j):
    q[ii]=j;update();t=tip(a)
    return np.r_[t.translation-.005*t.rotation[:,2]-w[:3],.12*(t.rotation@vec-aim),.002*(j-seed)]
   r=least_squares(err,seed,bounds=(lo,hi),max_nfev=45)
   e=err(r.x);t=tip(a);pt=t.translation-.005*t.rotation[:,2];v=t.rotation@vec
   cloud=shape(a)
   cupgap=np.maximum(cloud[:,2]-.515,np.linalg.norm(cloud[:,:2]-[-.175,-.401],axis=1)-.046).min()
   bottom=pt-.102*v
   off=np.linalg.norm(bottom[:2]-[-.175,-.401])
   res.append([np.linalg.norm(e[:3])*1000,np.linalg.norm(e[3:6])/.12*57,np.max(abs(seed-r.x)),max(0,off-.026)*1000 if bottom[2]<.52 and w[3]>.9 else 0])
   tube=pt+np.outer(np.linspace(-.102,.06,40),v)
   rig=np.vstack([cloud,tube])
   obstacle=min(np.maximum(rig[:,2]-z,np.linalg.norm(rig[:,:2]-[x,y],axis=1)-rad).min() for x,y,z,rad in [(.105,-.65,.535,.035),(0,-.66,.515,.06),(-.21,-.579,.48,.045),(-.09,-.56,.475,.055)])
   margins.append([cupgap,cloud[:,2].min()-.411,other.query(cloud)[0].min(),obstacle])
   seed=r.x.copy()
  initial=np.array(dest)
  if dest[2]==.515:
   for mid in [home,np.array([.71,-.67,-.16,-1.45,.83,-.04,0])]:
    gaps=[]
    for j in np.vstack([np.linspace(home,mid,40),np.linspace(mid,seed,60)]):
     q[ii]=j;update();p=shape(a)
     gaps.append([np.maximum(p[:,2]-.414,p[:,1]+.33).min(),other.query(p)[0].min()])
    print('entry table and arm margins mm (edge y=-.33 assumed)',np.round(np.min(gaps,0)*1000,1))
 print(ang,inter,'max pos mm/axis deg/joint step rad/rim error mm',np.round(np.max(res,0),2),'min cup/table gap mm',np.round(1000*np.min(margins,0),1),flush=True)
for ang in [-1.6,-2.5]:
 for xy in [[-.025,-.355]]:
  route(start,xy,ang)
