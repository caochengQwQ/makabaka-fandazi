from tube_check import *
a='right'
q[armidx(a)]=[-.6201,.7275,.9384,1.1388,-1.1871,.4319,-.1463]
fingers(a,.047);update()
for s in arms:
 p=points('right_gripper_finger_'+s+'_link')
 for z in [.505,.515,.52]:
  r=p[p[:,2]<z]
  print(s,z,round((np.linalg.norm(r[:,:2]-[-.175,-.401],axis=1).min()-.046)*1000,2))
