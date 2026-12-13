from carry import *
b="right";ri=armidx(b)
lj=read('firm3');rj=q[ri].copy()
cloudl=cKDTree(shape(a))
def state(j):
 q[ri]=j;update();t=tip(b);p=shape(b)
 return np.r_[t.translation,t.rotation[:,2],np.maximum(p[:,2]-.443,p[:,1]+.268).min(),np.maximum(p[:,2]-.558,np.linalg.norm(p[:,:2]-[-.078,-.466],axis=1)-.061).min(),p[:,0].min(),p[:,1].min(),p[:,2].min(),cloudl.query(p)[0].min()]
rm=np.array([.69,.68,.16,1.46,-.83,.04,0])
rh=rm.copy();rh[3]=1.94
if __name__=='__main__':
 print(model.lowerPositionLimit[ri],model.upperPositionLimit[ri])
 for x in np.linspace(rj,rm,8):print(state(x))
 print(state(rh))
def rsolve(c,start,ang=75,yaw=40):
 g,h=np.deg2rad([ang,yaw]);z=np.array([np.sin(h)*np.sin(g),-np.cos(h)*np.sin(g),-np.cos(g)])
 def err(x):
  q[ri]=x;update();t=tip(b)
  return np.r_[t.translation-c,.093*(t.rotation[:,2]-z),.095*t.rotation[2,0],.009*(x-start)]
 return least_squares(err,start,bounds=(model.lowerPositionLimit[ri]+.04,model.upperPositionLimit[ri]-.04)).x
def rsweep(j,k):
 vals=np.array([state(x) for x in np.linspace(j,k,16)])
 print(k,vals[-1,:6],vals[:,6:].min(0))
