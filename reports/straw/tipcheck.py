from carry import *
import sys
fingers(a,.010);fingers("right",.015)
q[armidx("right")]=[.7275,.5915,-.196,1.557,-.9891,-.6529,.7509]
q[ii]=[-.719,-1.0057,-.8811,-1.2652,1.3536,.5522,.5783];update()
offset=tip(a).rotation.T@np.array([0,0,-.114])-[0,0,.013]
tree=cKDTree(shape('right'))
def pos(j):
 q[ii]=j;update();t=tip(a);p=shape(a)
 return np.r_[t.translation,t.act(offset),tree.query(p)[0].min(),np.maximum(np.linalg.norm(p[:,:2]-[-.09,-.44],axis=1)-.04,p[:,2]-.61).min()]
if __name__=='__main__':
 j=np.array([float(x) for x in [l for l in open('reports/straw/run.log') if l.startswith('feedback ')][-1].split()[4:11]])
 print('now',pos(j))
 for v in sys.argv[1:]:
  k=np.array(json.loads(v));print('goal',pos(k),'sweep',np.min([pos(x) for x in np.linspace(j,k,19)],0)[5:]);j=k
