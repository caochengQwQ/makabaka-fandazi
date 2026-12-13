from tube_check import *
rng=np.random.default_rng(391)
cup=np.array([-.18,-.397,.46])
def fit(a,c,axis=None):
 ii=armidx(a);lo=model.lowerPositionLimit[ii]+.033;hi=model.upperPositionLimit[ii]-.033
 fingers(a,.047 if a=='right' else .026);update()
 local=(shape(a)-tip(a).translation)@tip(a).rotation
 def error(j):
  q[ii]=j;update();t=tip(a);p=local@t.rotation.T+t.translation
  if a=='right':
   return np.r_[t.translation-.023*t.rotation[:,2]-c,.1*t.rotation[2,0],.1*t.rotation[2,2],2*min(0,p[:,2].min()-.428)]
  return np.r_[t.translation-.006*t.rotation[:,2]-c,.09*(t.rotation[:,0]-u),2*min(0,p[:,2].min()-.414)]
 vals=[]
 for sign in (-1,1):
  if a=='left':u=sign*np.cross(axis,[0,0,1])
  for i in range(12):
   r=least_squares(error,rng.uniform(lo,hi),bounds=(lo,hi),max_nfev=110)
   e=error(r.x)
   vals.append((np.linalg.norm(e),np.linalg.norm(e[:3]),shape(a).copy(),tip(a).rotation.copy(),r.x))
 best=min(vals,key=lambda v:v[0])
 print(a,c,'weighted residual, position error mm',np.round(np.array(best[:2])*1000,1),'approach',best[3][:,2],flush=True)
 return best
right=fit('right',cup)
axis=np.array([.056,-.083,0]);axis/=np.linalg.norm(axis)
for s in [.04,.08,.10]:
 left=fit('left',np.array([.061,-.465,.424])-axis*s,axis)
 print('nearest sampled arm points mm',round(cKDTree(left[2]).query(right[2])[0].min()*1000))
for c in [[-.105,-.405,.46],[-.07,-.395,.46]]:
 fit('right',np.array(c))
