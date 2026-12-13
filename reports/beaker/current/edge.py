from tube_check import *
import json
d=json.loads(next(l for l in open('reports/beaker/current/fresh.log') if l.startswith('get_joint_state True')).split(' ',2)[2])['joints']
a='left';ii=armidx(a);home=np.array([d[a+k]['position'] for k in names])
n=a+'_elbow_pitch_link';surfs[a][n]=cloud(a,n);fingers(a,.032)
mid=np.array([.71,-.67,-.16,-1.45,.83,-.04,0])
for end in [mid,[.57,-.53,.0,-1.45,.8,-.04,.0]]:
 out=[]
 for j in np.linspace(home,end,90):
  q[ii]=j;update();p=shape(a)
  out.append([np.maximum(p[:,2]-.414,p[:,1]+y).min() for y in [.22,.25,.28,.30,.31,.32,.33,.34]])
 print('edge sensitivity mm',np.round(1000*np.min(out,axis=0),1))
