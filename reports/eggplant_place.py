from eggplant_path import *
fingers(a,.02684)
initial=np.array([-.963,1.167,1.3112,1.1585,-.9392,.631,.1365])
q[ii]=initial
update()
R0=tip(a).rotation.copy()
def solve(xyz,phi,seed,angw=.025,margin=.052):
 def cost(j):
  q[ii]=j
  update()
  t=tip(a)
  rot=t.rotation
  tt=R0.T@rot
  return np.r_[t.translation-xyz, (rot[2]-R0[2])*.15,angw*(rot[:2,0]-[np.cos(phi),np.sin(phi)]),.004*(j-seed)]
 opt=least_squares(cost,seed,bounds=(model.lowerPositionLimit[ii]+margin,model.upperPositionLimit[ii]-margin),max_nfev=175)
 return opt.x
def fmt(j):
 return ' '.join('%.4f'%v for v in j)
def details(j):
 q[ii]=j
 update()
 r=tip(a).rotation
 print(fmt(j),'xyz',tip(a).translation,'phi %.2f'%np.arctan2(r[1,0],r[0,0]),'dz',r[2]-R0[2])
if __name__=='__main__':
 print(R0)
 j=initial
 for x,y,z,phi in [(.075,-.361,.548,.95),(.061,-.36,.604,.95),(-.045,-.36,.62,.6),(-.15,-.36,.62,.35),(-.256,-.36,.61,0),(-.26,-.36,.54,0),(-.26,-.36,.47,0)]:
  j=solve([x,y,z],phi,j)
  details(j)
poses=[initial]
for x,y,z,phi in [(.075,-.361,.548,.95),(.061,-.36,.604,.95),(.012,-.36,.618,.86),(-.045,-.36,.62,.65),(-.15,-.36,.62,.44),(-.23,-.365,.61,.25),(-.278,-.38,.58,.03),(-.278,-.38,.53,-.05),(-.278,-.38,.49,-.05),(-.278,-.38,.466,-.05)]:
 poses.append(solve([x,y,z],phi,poses[-1]))
def check(x,y):
 arr=[]
 for t in np.linspace(0,1,13):
  j=(1-t)*x+t*y
  p=geom(j)
  pose=tip(a)
  r=pose.rotation@R0.T
  c=np.linspace([.07,-.056,.006],[-.072,.057,.012],21)@r.T+pose.translation
  dist=[]
  for ob,rr in [([-.078,-.39,.472],.065),([-.186,-.552,.48],.071),([.06,-.56,.46],.05)]:
   dist.append(min(np.linalg.norm(p-ob,axis=1).min(),np.linalg.norm(c-ob,axis=1).min()-.029)-rr)
  arr.append([*dist,p[:,2].min(),c[:,2].min()-.028,p[:,0].min(),p[:,1].max()])
 print(np.min(arr,axis=0), 'maxY',np.max(arr,axis=0)[-1])
if __name__=='__main__':
 for i in range(1,len(poses)):
  print(i,end=' ');details(poses[i]);check(poses[i-1],poses[i])
