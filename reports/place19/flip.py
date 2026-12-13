from tube_check import *
for a in arms:
 ii=armidx(a);lo=model.lowerPositionLimit[ii]+.02;hi=model.upperPositionLimit[ii]-.02
 for h in [.68,.585]:
  for ang in [25,45,65]:
   g=np.deg2rad(ang)
   def err(j):
    q[ii]=j;update();t=tip(a);R=t.rotation
    return np.r_[t.translation-.004*R[:,2]-[-.134,-.49,h],.13*R[2,0],.13*(R[2,1]+np.cos(g)),.13*(R[2,2]+np.sin(g))]
   r=min([least_squares(err,s,bounds=(lo,hi),max_nfev=85) for s in np.random.default_rng(7).uniform(lo,hi,(12,7))],key=lambda r:r.cost)
   err(r.x);print(a,h,ang,np.round(r.fun*1000,1),r.x,tip(a).rotation[2])
