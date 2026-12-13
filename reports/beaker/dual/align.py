exec(open('reports/beaker/dual/pair.py').read().split("right=fit")[0].replace('.1*t.rotation[2,2]', 'min(0,t.rotation[2,2]+.35)*.1'))
axis=np.array([.056,-.083,0]);axis/=np.linalg.norm(axis)
left=fit('left',np.array([.061,-.465,.424])-axis*.08,axis)
vec=left[3].T@axis
for xy in [[-.175,-.401],[-.105,-.405],[-.07,-.395],[-.14,-.37]]:
 right=fit('right',np.array([*xy,.46]))
 a='left';ii=armidx(a);lo=model.lowerPositionLimit[ii]+.033;hi=model.upperPositionLimit[ii]-.033
 fingers(a,.017);update();local=(shape(a)-tip(a).translation)@tip(a).rotation
 tree=cKDTree(right[2])
 def err(j):
  q[ii]=j;update();t=tip(a);p=local@t.rotation.T+t.translation
  return np.r_[t.translation-.006*t.rotation[:,2]-[*xy,.55],.11*(t.rotation@vec-[0,0,1]),np.minimum(0,np.maximum(p[:,2]-.525,np.linalg.norm(p[:,:2]-xy,axis=1)-.06)).min()*2]
 samples=[]
 for k in range(10):
  r=least_squares(err,rng.uniform(lo,hi),bounds=(lo,hi),max_nfev=90)
  e=err(r.x);samples.append((np.linalg.norm(e)*1000,np.linalg.norm(e[:3])*1000,np.linalg.norm(e[3:6])/.11*57,tree.query(shape(a))[0].min()*1000))
 print('alignment score, center error mm, axis deg, nearest sampled points mm',np.round(min(samples),1),flush=True)
