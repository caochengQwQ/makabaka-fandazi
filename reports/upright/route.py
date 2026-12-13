from now import *
mid=np.array([.71,-.67,-.16,-1.45,.83,-.04,0])
pick=np.array([-.397,-1.357,-.728,-.643,.779,-.382,.316])
def check(j):
 q[ii]=j;update();p=shape(a)
 table=np.maximum(p[:,2]-.417,p[:,1]+.25).min()
 obst=min(np.maximum(p[:,2]-z,np.linalg.norm(p[:,:2]-[x,y],axis=1)-r).min() for x,y,r,z in [(.09,-.39,.03,.45),(.096,-.48,.09,.45),(-.128,-.495,.061,.54),(.18,-.75,.055,.56),(.045,-.688,.12,.52),(-.01,-.61,.055,.49)])
 return np.r_[table,obst,other.query(p)[0].min(),p[:,0].min(),p[:,0].max()]
def sweep(j,k):
 v=np.array([check(x) for x in np.linspace(j,k,71)])
 print('min',v.min(0),'maxX',v[:,4].max(),'tip',tip(a).translation)
if __name__=='__main__':
 print('pick',report(pick))
 for el in [-1.,-1.3,-1.55,-1.8,-2.]:
  pre=pick.copy();pre[3]=el
  sweep(mid,pre)
 for m in [mid,[.83,-.60,-.16,-1.75,.83,-.04,0],[.87,-.57,-.16,-1.95,.83,-.04,0]]:
  sweep(home,m);sweep(m,pre)
