from tube_check import *
for a in arms:
 ii=armidx(a);lo=model.lowerPositionLimit[ii]+.021;hi=model.upperPositionLimit[ii]-.021
 print(a,lo,hi,flush=True)
 fingers(a,.028);update();t=tip(a)
 f=(shape(a)-t.translation)@t.rotation
 f=f[ConvexHull(f).vertices]
 for y in [-.398,-.427,-.46,-.49]:
  for ang in [25,45,65,80]:
   g=np.deg2rad(ang);v=np.array([.04,-.999,0]);u=np.array([.999,.04,0]);z=v*np.sin(g)-[0,0,np.cos(g)]
   c=[.085-.04*(y+.398),y,.426]
   def err(j):
    q[ii]=j;update();t=tip(a);R=t.rotation
    return np.r_[t.translation-.004*R[:,2]-c,.12*(R[:,0]-flip*u),.09*(R[:,2]-z)]
   res=[]
   for flip in [1,-1]:
    for s in np.random.default_rng(41).uniform(lo,hi,(4,7)):
     r=least_squares(err,s,bounds=(lo,hi),max_nfev=65)
     err(r.x);res.append((np.linalg.norm(r.fun),r.x,tip(a).rotation[:,2].copy(),shape(a)[:,2].min()))
   e,j,w,h=min(res,key=lambda r:r[0]);print(y,ang,round(e*1000,1),j,w,round(h,3),flush=True)
