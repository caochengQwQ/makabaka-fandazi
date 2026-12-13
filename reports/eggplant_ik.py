import numpy as np, pinocchio as pin
from scipy.optimize import least_squares
from pathlib import Path
from scipy.spatial.transform import Rotation
base=Path('lite_hackthon_repo-main/lite_ws/src')
model=pin.buildModelFromUrdf(str(base/'lite_move_controller/lite_ik_node/config/model/lite_000_asm.urdf'))
d=model.createData()
q=pin.neutral(model)
np.set_printoptions(precision=4,suppress=True)
def idx(n):return model.joints[model.getJointId(n)].idx_q
def frame(n):return d.oMf[model.getFrameId(n)]
def update():
 pin.framesForwardKinematics(model,d,q)
def mesh(n):
 f=base/f'lite_motor_controller/lite_description/meshes/{n}_collision.stl'
 if not f.exists():f=f.with_name(n+"_visual.stl")
 return np.unique(np.fromfile(f,dtype='3f,(3,3)f,u2',offset=84)['f1'].reshape(-1,3),axis=0).astype(float)
def points(n):
 t=frame(n)
 return mesh(n)@t.rotation.T+t.translation
arms=['left','right']
names=['_shoulder_pitch','_shoulder_roll','_shoulder_yaw','_elbow_pitch','_wrist_yaw','_wrist_roll','_wrist_pitch']
def armidx(a):return [idx(a+i) for i in names]
def tip(a):return frame(a+'_gripper_tip_middle_link')
def fingers(a,g):
 for n in ('_gripper','_gripper_passive_joint'):q[idx(a+n)]=g
for a,j in zip(arms,[[.0357,-1.5549,-.10834,-.06784,.714665,-.248129,-.09473],[.004638,1.5058,.04449,.120385,-.76931,.11294,.03183]]):
 q[armidx(a)]=j
 fingers(a,.0237)
update()
start=q.copy()
if __name__=='__main__':
 for a in arms:
  print(a,armidx(a),tip(a),Rotation.from_matrix(tip(a).rotation).as_quat())
  for n in ['_shoulder_roll_link','_elbow_pitch_link','_wrist_pitch_link','_gripper_tip_middle_link']:
   print(n,frame(a+n).translation)
  for n in ['_gripper_finger_left_link','_gripper_finger_right_link']:
   p=(points(a+n)-tip(a).translation)@tip(a).rotation
   print(n,p.min(0),p.max(0))
def test(a,goal,angle,flip,tilt=0.,margin=.04,seed=None,free=False):
 ii=armidx(a)
 s=1 if a=='left' else -1
 low=model.lowerPositionLimit[ii]+margin
 high=model.upperPositionLimit[ii]-margin
 x0=np.array([-.9,-1.35*s,0,-.55*s,.1*s,0,.5*s]) if seed is None else seed
 x0=np.clip(x0,low,high)
 ang=angle+flip*np.pi
 u=np.array([np.cos(ang),np.sin(ang),0])
 w=np.array([np.sin(angle)*np.sin(tilt),-np.cos(angle)*np.sin(tilt),-np.cos(tilt)])
 def cost(x):
  q[ii]=x
  update()
  t=tip(a)
  return np.r_[t.translation-goal,(t.rotation[:,0]-u)*(.0 if free else .14),(t.rotation[:,2]-w)*(.0 if free else .09),.0002*(x-x0)]
 res=least_squares(cost,x0,bounds=(low,high),max_nfev=140)
 err=cost(res.x)
 t=tip(a)
 return np.linalg.norm(err),np.linalg.norm(err[:3]),res.x,t.translation.copy(),t.rotation.copy()
if __name__=='__main__':
 for a in arms:
  fingers(a,.038)
  for goal in [[.038,-.466,.435],[.014,-.44,.435],[0,-.422,.435],[0,-.422,.535]]:
   for mode in ['free','grasp']:
    best=min([test(a,goal,.8,flip,tilt,free=mode=='free',seed=[-.8,-1.2*s,y,-.7*s,0,0,0]) for s in [1 if a=='left' else -1] for y in [-1.,0.,1.] for flip in [0,1] for tilt in [.0,.65]],key=lambda r:r[0])
    c,e,j,p,R=best
    q[armidx(a)]=j
    update()
    zmin=min(points(a+'_gripper_finger_'+side+'_link')[:,2].min() for side in arms)
    print(a,goal,mode,'err',round(e*1000),'minZ',round(zmin*1000),'x',R[:,0],'z',R[:,2],j)
