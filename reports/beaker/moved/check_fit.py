from tube_check import *
a='right'
axis=np.array([.056,-.083,0]);axis/=np.linalg.norm(axis)
rng=np.random.default_rng(123)
ii=armidx(a);lo=model.lowerPositionLimit[ii]+.04;hi=model.upperPositionLimit[ii]-.04
fingers(a,.028);update()
local=(shape(a)-tip(a).translation)@tip(a).rotation
cup=np.array([-.09,-.397])
for s in [.065,.075,.085,.095,.105]:
 c=np.array([.061,-.465,.424])-axis*s
 def err(j):
  q[ii]=j;update();t=tip(a)
  return np.r_[t.translation-.006*t.rotation[:,2]-c,.095*(t.rotation[:,0]-u),min(0,(local@t.rotation[2]).min()+t.translation[2]-.414)*2]
 fits=[]
 for sign in [1,-1]:
  u=sign*np.cross(axis,[0,0,1])
  for _ in range(12):
   r=least_squares(err,rng.uniform(lo,hi),bounds=(lo,hi),max_nfev=90);e=err(r.x)
   t=tip(a);pts=shape(a)
   # Signed projected clearance to the approximate cup wall and rim
   low=pts[pts[:,2]<.51]
   gap=np.linalg.norm(low[:,:2]-cup,axis=1).min(initial=1.)-.047
   center=t.translation-.006*t.rotation[:,2]
   below=(pts-center)@axis
   # Once upright, +axis points up. Check remaining insertion above the bottom.
   reach=.14-s+below.min()
   fits.append([np.linalg.norm(e)*1e3,gap*1000,reach*1000,axis@t.rotation[:,2],*(t.rotation[:,2])])
 print('from cap',s,'weighted error mm, gap mm, bottom beyond lowest gripper mm, tool dot axis, approach',np.round(min(fits),3),'max gap and insertion among fits',np.round(np.max([x[1:3] for x in fits if x[0]<5] or [[-999,-999]],0),1))
