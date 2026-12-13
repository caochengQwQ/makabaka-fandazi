from tube_check import *
for a in arms:
 fingers(a,.016);update()
 for n in surfs[a]:
  if 'finger' not in n:continue
  p=(points(n)-tip(a).translation)@tip(a).rotation
  for h in [0,-.01,-.02,-.03,-.04]:
   f=p[abs(p[:,2]-h)<.005]
   if len(f):print(n,h,f.min(0),f.max(0))
 ii=armidx(a);lo=model.lowerPositionLimit[ii]+.01;hi=model.upperPositionLimit[ii]-.01
 print(a,lo,hi)
 for mode,z in [('body',.527),('cap',.578),('lift',.665),('top',.717),('top',.578)]:
  c=np.array([-.03,-.414,z])
  def err(j):
   q[ii]=j;update();t=tip(a);R=t.rotation
   return np.r_[t.translation-R[:,2]*.012-c,.12*R[2,0],.12*(R[:,2]+[0,0,1]) if mode=='top' else .12*R[2,2]]
  r=min([least_squares(err,j,bounds=(lo,hi),max_nfev=100) for j in np.random.default_rng(4).uniform(lo,hi,(16,7))],key=lambda r:r.cost)
  print(a,mode,z,err(r.x),tip(a).rotation[:,2],r.x,flush=True)
