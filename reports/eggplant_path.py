from eggplant_ik import *
a='right'
demo=np.array([.608,.5397,.1657,2.0106,-.8944,.0419,.0052])
ii=armidx(a)
ls=[a+'_'+s+'_link' for s in ['elbow_pitch','wrist_yaw_motor','wrist_roll_motor','wrist_pitch','gripper_finger_left','gripper_finger_right']]
meshes={n:mesh(n) for n in ls}
def geom(j):
 q[ii]=j
 update()
 return np.vstack([p@frame(n).rotation.T+frame(n).translation for n,p in meshes.items()])
def path(x,y):
 for f in np.linspace(0,1,11):
  p=geom(x+f*(y-x))
  low=p[p[:,2]<.47]
  print(round(f,2),'tip',tip(a).translation,'min',p.min(0),'max',p.max(0),'low y',np.round(low[:,1].min(),3) if len(low) else None)
if __name__=='__main__':path(start[ii],demo)
