from tube_check import *
rng=np.random.default_rng(391)
cup=np.array([-.18,-.395,.51])
for a in ["left"]:
 ii=armidx(a);lo=model.lowerPositionLimit[ii]+.033;hi=model.upperPositionLimit[ii]-.033
 fingers(a,.028);update();local=(shape(a)-tip(a).translation)@tip(a).rotation
 for ang in ([304,90,100] if a=='left' else [304,90,100]):
  axis=np.array([np.cos(np.deg2rad(ang)),np.sin(np.deg2rad(ang)),0])
  for c in ([np.array([.061,-.465,.424])-axis*s for s in [.045,.075,.095]] if ang==304 else [np.array([.15,-.422,.42]),np.array([.13,-.412,.42])]):
   out=[]
   for sign in [1,-1]:
    u=sign*np.cross(axis,[0,0,1])
    def err(j):
     q[ii]=j;update();t=tip(a);p=local@t.rotation.T+t.translation
     return np.r_[t.translation-.006*t.rotation[:,2]-c,.09*(t.rotation[:,0]-u),min(0,p[:,2].min()-(.414 if ang==304 else .411))*2,np.minimum(0,np.maximum(p[:,2]-.525,np.linalg.norm(p[:,:2]-cup[:2],axis=1)-.062)).min()]
    for k in range(6):
     r=least_squares(err,rng.uniform(lo,hi),bounds=(lo,hi),max_nfev=110)
     e=err(r.x);rot=tip(a).rotation.copy();v=rot.T@axis
     if np.linalg.norm(e)>.01:out.append((np.linalg.norm(e)*1000,999));continue
     def insert(j):
      q[ii]=j;update();t=tip(a);p=local@t.rotation.T+t.translation
      return np.r_[t.translation-.006*t.rotation[:,2]-cup-[0,0,.07],.11*(t.rotation@v-[0,0,1]),np.minimum(0,np.maximum(p[:,2]-.53,np.linalg.norm(p[:,:2]-cup[:2],axis=1)-.065)).min()]
     b=min(np.linalg.norm(least_squares(insert,j,bounds=(lo,hi),max_nfev=90).fun) for j in [r.x,rng.uniform(lo,hi)])
     out.append((np.linalg.norm(e)*1000,b*1000))
   print(a,ang,c,'pick/place weighted residual mm',np.round(min(out,key=lambda x:x[0]+x[1]),2),flush=True)
