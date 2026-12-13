from tube_check import *
rng=np.random.default_rng(119)
axis=np.array([.056,-.083,0]);axis/=np.linalg.norm(axis)
for a in ["left"]:
 ii=armidx(a);lo=np.r_[model.lowerPositionLimit[ii]+.033,0,.004,-.009];hi=np.r_[model.upperPositionLimit[ii]-.033,.107,.016,.009]
 for opening in [.024,.03]:
  fingers(a,opening);update();local=(shape(a)-tip(a).translation)@tip(a).rotation
  solutions=[]
  for sign in [-1,1]:
   u=sign*np.cross(axis,[0,0,1])
   def err(x):
    q[ii]=x[:7];update();t=tip(a);p=local@t.rotation.T+t.translation
    c=np.array([.061,-.465,.424])-axis*x[7]
    return np.r_[t.translation-x[8]*t.rotation[:,2]+x[9]*t.rotation[:,1]-c,.09*(t.rotation[:,0]-u),min(0,p[:,2].min()-.414)*2,np.minimum(0,np.maximum(p[:,2]-.525,np.linalg.norm(p[:,:2]-[-.18,-.395],axis=1)-.062)).min()*2]
   for i in range(16):
    r=least_squares(err,rng.uniform(lo,hi),bounds=(lo,hi),max_nfev=100)
    e=err(r.x);solutions.append([np.linalg.norm(e)*1000,np.linalg.norm(e[:3])*1000,np.linalg.norm(e[3:6])/.09*57,e[6]*500,e[7]*500,r.x[7]*1000])
  print(a,opening,'cost, position mm, angle deg, desk and cup margins relative to clearance mm, cap offset mm',np.round(min(solutions),1),flush=True)
