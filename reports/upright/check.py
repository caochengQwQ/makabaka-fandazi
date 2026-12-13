from clearance import *
import json
data=json.loads(next(l for l in open('reports/upright/post.log') if l.startswith('get_joint_state')).split(' ',2)[2])['joints']
for b in arms:
 q[armidx(b)]=[data[b+k]['position'] for k in names]
 n=b+'_elbow_pitch_link';surfs[b][n]=cloud(b,n)
update()
home=q[ii].copy()
print('home',home,tip(a).translation,tip('right').translation)
for seed in [[-.397,-1.521,-.586,-.55,.583,-.366,.332],[-.66,-1.39,-1.137,-.562,1.281,-.132,.428]]:
 q[ii]=seed;update();t=tip(a);axis=t.rotation.T@np.array([-.06,.9982,0.])
 print('pick',t.translation-.004*t.rotation[:,2],axis)
 for delta in [0,.01,.02,.04]:
  q[ii]=seed;q[ii[0]]+=delta;update();print('pitch',delta,'min gap mm',(shape(a)[:,2].min()-.411)*1000)
 for z in [.635,.59,.565,.55]:
  def err(j):
   q[ii]=j;update();t=tip(a)
   return np.r_[t.translation-.004*t.rotation[:,2]-[-.175,-.401,z],.1*(t.rotation@axis-[0.,0.,1.])]
  r=min([least_squares(err,j,bounds=(lo,hi),max_nfev=85) for j in [seed,*seeds]],key=lambda r:r.cost)
  err(r.x);t=tip(a);bottom=t.translation-.004*t.rotation[:,2]-.105*t.rotation@axis
  print(z,'axis deg, base offset mm, base height',np.linalg.norm(r.fun[3:])*570,np.linalg.norm(bottom[:2]-[-.175,-.401])*1000,bottom[2])
