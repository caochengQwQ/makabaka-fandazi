from look import *
import json
v=json.loads(next(l for l in open('reports/place19/verify.log') if l.startswith('get_joint_state')).split(' ',2)[2])['joints']
for b in arms:
 q[armidx(b)]=[v[b+k]['position'] for k in names]
 fingers(b,v[b+'_gripper']['position'])
update()
j=q[ii].copy()
for dest in [high,look]:
 vals=[]
 for x in np.linspace(j,dest,61):
  q[ii]=x;update();p=shape(a)
  vals.append([np.maximum(p[:,2]-.42,p[:,1]+.25).min(),np.maximum(p[:,2]-.455,np.linalg.norm(p[:,:2]-[.085,-.4],axis=1)-.033).min(),np.maximum(p[:,2]-.52,np.linalg.norm(p[:,:2]-[-.134,-.49],axis=1)-.052).min(),p[:,0].max()])
 print('table, cap, cup clearance',np.min(vals,axis=0)[:3],'outer x',np.max(vals,axis=0)[3]);j=dest
