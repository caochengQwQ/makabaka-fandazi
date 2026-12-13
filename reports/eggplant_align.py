from eggplant_path import *
from scipy.spatial import cKDTree
import sys
rng=np.random.default_rng(3)
def surface(n):
 f=base/f'lite_motor_controller/lite_description/meshes/{n}_visual.stl'
 tri=np.fromfile(f,dtype='3f,(3,3)f,u2',offset=84)['f1'].astype(float)
 area=np.linalg.norm(np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]),axis=1)
 t=tri[rng.choice(len(tri),35000,p=area/area.sum())]
 return np.einsum('ij,ijk->ik',rng.dirichlet([1]*3,len(t)),t)
surfs={n:surface(n) for n in ls[1:]}
def cloud(name):
 with open(Path.home()/'.cache/lite_vision/depth'/('20261212_'+name+'_points.pcd'),'rb') as f:
  while True:
   s=f.readline()
   if s.startswith(b'DATA '):break
  p=(np.fromfile(f,'<f4').reshape(-1,3) if b'binary' in s else np.loadtxt(f))
 return (p@frame('head_camera_link').rotation.T+frame('head_camera_link').translation)
def align(j,g,name):
 fingers('right',g)
 geom(j)
 p=cloud(name)
 p=p[(p[:,2]>.5)&(p[:,2]<.75)&(p[:,0]>-.22)&(p[:,0]<.16)&(p[:,1]>-.51)&(p[:,1]<-.19)]
 m=np.vstack([v@frame(n).rotation.T+frame(n).translation for n,v in surfs.items()])
 tree=cKDTree(m)
 for ini in [[.04,0,0],[.055,-.025,0],[.065,.01,.02],[.03,-.02,-.02]]:
  delta=np.array(ini)
  for k in range(45):
   dist,ids=tree.query(p+delta)
   sel=dist<max(.006,.025-.001*k)
   delta+=np.mean(m[ids[sel]]-p[sel]-delta,axis=0)*1.55
  print(len(p),sel.sum(),np.percentile(dist,[25,50,80]),delta)
if __name__=='__main__':align([-1.117,1.015,1.444,1.2,-1.024,.566,.37],.041,'154027')
