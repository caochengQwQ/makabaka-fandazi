from tube_check import *
axis=np.array([.08,-.112,0]);axis/=np.linalg.norm(axis)
rng=np.random.default_rng(123)
for a in ["left"]:
 fingers(a,.028);ii=armidx(a)
 lo=model.lowerPositionLimit[ii]+.04;hi=model.upperPositionLimit[ii]-.04
 update()
 local=(shape(a)-tip(a).translation)@tip(a).rotation
 for s in [0,15,30,45,60,75,90,105,120,135,150,165]:
  axis=np.array([np.cos(np.deg2rad(s)),np.sin(np.deg2rad(s)),0]);c=np.array([.15,-.423,.423])
  def err(j):
   q[ii]=j;update();t=tip(a)
   return np.r_[t.translation-.006*t.rotation[:,2]-c,.095*(t.rotation[:,0]-u),min(0,(local@t.rotation[2]).min()+t.translation[2]-.413)*2]
  fits=[]
  for sign in [1,-1]:
   u=sign*np.cross(axis,[0,0,1])
   for _ in range(5):
    r=least_squares(err,rng.uniform(lo,hi),bounds=(lo,hi),max_nfev=90)
    e=err(r.x);fits.append((np.linalg.norm(e)*1000,np.linalg.norm(e[:3])*1000,np.linalg.norm(e[3:6])/.095*57,shape(a)[:,2].min()*1000))
  print(a,'angle deg',s,'weighted error, position error mm, axis deg, minZ mm',np.round(min(fits),1),flush=True)
