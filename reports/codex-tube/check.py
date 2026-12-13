from tube_check import *
def ray(u,v):
 x=(u-653.6)/907;y=(v-375.5)/907
 return np.array([-x,(y-1)/2**.5,-(y+1)/2**.5])
o=np.array([0,-.108275,1.010])
def point(u,v,z):
 r=ray(u,v);return o+r*((z-o[2])/r[2])
for uv in [(570,577),(604,712)]:print('tube',point(*uv,.418))
for v in [670,680,690,700]:
 b=point(905,v,.414);r=ray(925,611);print('cup',b,o+r*((b[1]-o[1])/r[1]))
for a in arms:
 ii=armidx(a);lo=model.lowerPositionLimit[ii]+.025;hi=model.upperPositionLimit[ii]-.025
 fingers(a,.024);update()
 t=tip(a)
 f=np.vstack([(p@frame(n).rotation.T+frame(n).translation-t.translation)@t.rotation for n,p in surfs[a].items() if 'finger' in n])
 print(a,f.min(0),f.max(0))
 for y in [-.425,-.405,-.385]:
  c=np.array([.033-.257*(y+.378),y,.418])
  for flip in [1,-1]:
   def err(j):
    q[ii]=j;update();t=tip(a);R=t.rotation
    return np.r_[t.translation-R[:,2]*.004-c,.09*(R[:,0]-flip*np.array([.969,.247,0])),min(0,(f@R[2]).min()+t.translation[2]-.410),max(0,R[2,2]+.3)*.08]
   r=min([least_squares(err,j,bounds=(lo,hi),max_nfev=65) for j in np.random.default_rng(4).uniform(lo,hi,(8,7))],key=lambda r:r.cost)
   err(r.x);print(c,flip,'err mm',np.round(1000*r.fun,1),'min z',round(shape(a)[:,2].min(),4),'approach',tip(a).rotation[:,2])
