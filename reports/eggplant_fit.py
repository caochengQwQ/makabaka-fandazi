from eggplant_ik import *
def fit(a,center,phi,clear=.006):
 ii=armidx(a)
 s=1 if a=='left' else -1
 low=model.lowerPositionLimit[ii]+.032
 high=model.upperPositionLimit[ii]-.032
 fingers(a,.036)
 update()
 local=np.vstack([(points(a+'_gripper_finger_'+side+'_link')-tip(a).translation)@tip(a).rotation for side in arms])
 def opt(x0,flip):
  x0=np.clip(x0,low,high)
  u=np.array([np.cos(phi),np.sin(phi),0])*flip
  def cost(x,details=False):
   q[ii]=x
   update()
   t=tip(a)
   # check grasp pad 12mm back from tool end
   pos=t.translation-.012*t.rotation[:,2]
   zmin=(local@t.rotation[2]).min()+t.translation[2]
   if details:return pos-center,t.rotation[:,0]-u,zmin,t.rotation.copy()
   return np.r_[pos-center,(t.rotation[:,0]-u)*.095,min(zmin-(center[2]-.021+clear),0)*2,.01*(t.rotation[:,2]-[0,0,-1]),x*.0006]
  res=least_squares(cost,x0,bounds=(low,high),max_nfev=100)
  err,axis,zmin,R=cost(res.x,True)
  return round(np.linalg.norm(res.fun)*1000,2),np.round(err*1000,1),round(np.linalg.norm(axis)*57,1),round((zmin-(center[2]-.021))*1000,1),R[:,2],res.x
 return min([opt([-.98,-1.3*s,y,-.55*s,0,0,0],flip) for y in [-1,0,1] for flip in [1,-1]],key=lambda x:x[0])
