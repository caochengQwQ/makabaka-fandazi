from tube_check import *
import json
data=json.loads(next(l for l in open('reports/place19/start.log') if l.startswith('get_joint_state')).split(' ',2)[2])['joints']
for b in arms:
 q[armidx(b)]=[data[b+k]['position'] for k in names]
 fingers(b,data[b+'_gripper']['position'])
 n=b+'_elbow_pitch_link';surfs[b][n]=cloud(b,n)
update()
a='left';ii=armidx(a);home=q[ii].copy();other=cKDTree(shape('right'))
def report(j):
 q[ii]=j;update();t=tip(a);p=shape(a)
 return np.r_[t.translation,t.rotation[:,2],p[:,1].min(),p[:,2].min(),other.query(p)[0].min(),p[:,0].min(),p[:,0].max()]
if __name__=='__main__':
 print('home',home,report(home))
 for k in [4,5,6]:
  for u in [-.15,.15]:
   j=home.copy();j[k]+=u;print(k,u,report(j))
 print('tilt, center error mm, axis error deg, clearance mm, joint angles')
 lo=model.lowerPositionLimit[ii]+.022;hi=model.upperPositionLimit[ii]-.022
 u=np.array([.976,.218,0]);v=np.array([.218,-.976,0])
 rng=np.random.default_rng(45)
 for angle in range(0,91,10):
  g=np.deg2rad(angle);z=v*np.sin(g)-np.array([0,0,np.cos(g)])
  def err(j):
   q[ii]=j;update();t=tip(a)
   return np.r_[t.translation-[.041,-.40,.423],.12*(t.rotation[:,0]-u),.06*(t.rotation[:,2]-z)]
  r=min([least_squares(err,s,bounds=(lo,hi),max_nfev=70) for s in [np.array([-.612,-1.54,-.846,-.486,1.025,-.133,.531]),*rng.uniform(lo,hi,(5,7))]],key=lambda r:r.cost)
  p=report(r.x)
  print(angle,round(np.linalg.norm(r.fun[:3])*1000,1),round(np.linalg.norm(r.fun[3:6])/.12*57,1),round((p[7]-.412)*1000,1),r.x)
