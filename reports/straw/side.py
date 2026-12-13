from carry import *
a='right';ii=armidx(a)
h=np.array([.012,1.466,.09,.251,.244,.081,-.031])
m=mid*np.array([1,-1,-1,-1,-1,1,-1])
fingers(a,.015)
def pose(j):
 q[ii]=j;update();return tip(a)
def fit(c,u,r):
 u=np.array(u)/np.linalg.norm(u)
 z=np.array([0,0,1]);x=np.cross(z,u);x/=np.linalg.norm(x)
 def err(j):
  t=pose(j)
  return np.r_[t.translation-c,.13*(t.rotation[:,2]-u),.06*(t.rotation[:,0]-x),.013*(j-r)]
 return least_squares(err,r,bounds=(model.lowerPositionLimit[ii]+.035,model.upperPositionLimit[ii]-.035)).x
def show(j,k):
 print(k,pose(k))
 vv=[]
 for v in np.linspace(j,k,31):
  pose(v);p=shape(a)
  vv.append([np.maximum(p[:,2]-.426,p[:,1]+.265).min(),np.maximum(np.linalg.norm(p[:,:2]-[-.09,-.43],axis=1)-.06,p[:,2]-.61).min(),p[:,0].max(),p[:,0].min()])
 print(np.min(vv,0),np.max(vv,0))
if __name__=='__main__':
 show(h,m)
 k=fit([-.315,-.225,.564],[.8,-.60,.22],m);show(m,k)
