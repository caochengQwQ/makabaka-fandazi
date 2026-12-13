exec(open('reports/beaker/current/clear.py').read().split('for xy in')[0])
from scipy.spatial.transform import Rotation
start=q[ii].copy()
tilt=Rotation.from_rotvec(np.cross(axis:=(t.rotation@vec),[0.,0.,1.])*1.571)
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
   margins.append([cupgap,cloud[:,2].min()-.411])
   seed=r.x.copy()
  initial=np.array(dest)
 print(ang,inter,'max pos mm/axis deg/joint step rad/rim error mm',np.round(np.max(res,0),2),'min cup/table gap mm',np.round(1000*np.min(margins,0),1),flush=True)
for ang in [-1.6,1.6,-2.5,2.5,0]:
 for xy in [[.04,-.38],[-.025,-.355],[-.08,-.39]]:
  route(start,xy,ang)
