from tube_check import *
axis=np.array([.08,-.112,0]);axis/=np.linalg.norm(axis)
rng=np.random.default_rng(123)
for a in ["left"]:
 fingers(a,.028);ii=armidx(a)
 lo=model.lowerPositionLimit[ii]+.04;hi=model.upperPositionLimit[ii]-.04
 update()
 local=(shape(a)-tip(a).translation)@tip(a).rotation
 for s in [0,.03,.06,.09]:
  c=np.array([.145,-.423+s,.422])
  def err(j):
   q[ii]=j;update();t=tip(a)
   return np.r_[t.translation-.009*t.rotation[:,2]-c,.095*(t.rotation[:,0]-u),min(0,(local@t.rotation[2]).min()+t.translation[2]-.413)*2]
  fits=[]
  for sign in [1,-1]:
   u=sign*np.cross(axis,[0,0,1])
   for _ in range(5):
    r=least_squares(err,rng.uniform(lo,hi),bounds=(lo,hi),max_nfev=90)
    e=err(r.x);fits.append((np.linalg.norm(e)*1000,np.linalg.norm(e[:3])*1000,np.linalg.norm(e[3:6])/.095*57,shape(a)[:,2].min()*1000))
  print(a,'nearer by additional mm',round(s*1000),'weighted error, position error mm, axis deg, minZ mm',np.round(min(fits),1),flush=True)
