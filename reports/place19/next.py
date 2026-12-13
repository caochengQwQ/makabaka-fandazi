from look import *
def read(n):
 v=json.loads(next(l for l in open('reports/place19/'+n+'.log') if l.startswith('get_joint_state')).split(' ',2)[2])['joints']
 for b in arms:
  q[armidx(b)]=[v[b+k]['position'] for k in names];fingers(b,v[b+'_gripper']['position'])
 update()
 return q[ii].copy()
def testnext(n,c):
 j=read(n);print('start',j,tip(a),frame('left_wrist_camera_link'))
 k=ik(c,j);print('goal',k)
 for x in np.linspace(j,k,4): print(report(x)[:8])
 print(tip(a))
if __name__=='__main__':testnext('above',[.14,-.412,.493])
