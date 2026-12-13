from tube_check import *
rng=np.random.default_rng(95)
for a in ['left']:
 ii=armidx(a); fingers(a,.047 if a=='right' else .027);update()
 t=tip(a)
 pts=(shape(a)-t.translation)@t.rotation
 wrist=a+'_wrist_pitch_link'
 whole=(points(wrist)-t.translation)@t.rotation
 _,ids=np.unique(np.round(whole/.005),axis=0,return_index=True)
 sample=whole[ids]; sample=sample[sample[:,2]>-.10]
 print(a,len(sample),flush=True)
 lo=np.r_[model.lowerPositionLimit[ii]+.033,.005, .45 if a=='right' else -.423]
 hi=np.r_[model.upperPositionLimit[ii]-.033,.019, .485 if a=='right' else -.38]
 def geometry(x,full=False):
  q[ii]=x[:7];update();t=tip(a);R=t.rotation;v=t.translation
  p=(whole if full else sample)@R.T+v
  if a=='right':
   c=np.array([-.175,-.401,x[-1]])
   gap=np.maximum(p[:,2]-.515,np.linalg.norm(p[:,:2]-c[:2],axis=1)-.046)
   u=np.array([R[2,0],max(0,abs(R[2,2])-.55)])
  else:
   c=np.array([.050-.06*(x[-1]+.395),x[-1],.425])
   gap=np.maximum(np.maximum(-.5-p[:,1],p[:,1]+.329),np.linalg.norm(p[:,[0,2]]-c[[0,2]],axis=1)-.021)
   u=R[:,0]-np.array([sign*.9982,sign*.06,0])
  floor=(pts@R[2]).min()+v[2]
  if full:return gap.min(),floor,R[:,2]
  return np.r_[v-R[:,2]*x[-2]-c,.11*u,2*min(0,gap.min()-.009),2*min(0,floor-(.428 if a=='right' else .429))]
 sol=[]
 for sign in [1,-1]:
  for _ in range(9):
   r=least_squares(geometry,rng.uniform(lo,hi),bounds=(lo,hi),max_nfev=80)
   sol.append((np.linalg.norm(r.fun),r.x))
 for e,x in sorted(sol,key=lambda r:r[0])[:3]:
  print(a,'score mm',round(e*1000,1),x,'wrist gap, floor, approach',geometry(x,True),flush=True)
