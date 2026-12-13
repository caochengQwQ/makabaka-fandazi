from tube_check import *
js=[0.48632270382557163,-0.8308304149153936,-0.16011413103106664,-1.7602607203181093,0.26289398041148637,-0.2699888580739406,-0.2350897301126813,-0.3631450811655954,1.4505775664033065,0.22741959209921447,1.6103095221548829,-0.09817776657234184,0.3691253918979682,0.042952772875399337,0.04694614592841469,0.015552221331328537]
for i,a in enumerate(arms):
 q[armidx(a)]=js[i*7:i*7+7];fingers(a,js[14+i]);surfs[a][a+'_elbow_pitch_link']=cloud(a,a+'_elbow_pitch_link')
update();p=shape('right');tree=cKDTree(p)
a='left';ii=armidx(a);j=q[ii].copy()
print(tip(a))
for gap in [.047,.008]:
 fingers(a,gap)
 for x in [.085,.06,.035]:
  for y in [-.31,-.34]:
   def cost(v):
    q[ii]=v;update();t=tip(a);R=t.rotation
    return np.r_[t.translation-[x,y,.497],.09*(R[:,2]-[-.23,-.97,0]),.08*R[2,0],.002*(v-j)]
   r=least_squares(cost,j,bounds=(model.lowerPositionLimit[ii]+.03,model.upperPositionLimit[ii]-.03))
   cost(r.x);l=shape(a)
   print(gap,tip(a).translation,r.x,'nearest vertices',round(1000*tree.query(l)[0].min()),'bounds',l.min(0),l.max(0))
