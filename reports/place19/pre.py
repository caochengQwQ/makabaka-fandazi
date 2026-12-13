from route import *
grab=np.array([-.7397,-1.3833,-.8687,-.3937,1.1131,.1555,.2351])
pre=grab.copy();pre[3]=-1.45
high=mid.copy();high[3]=-1.94
if __name__=='__main__':
 for j,k in [(home,high),(high,pre),(pre,grab)]:
  sweep(j,k)
  for x in np.linspace(j,k,6):print(report(x)[:8])
