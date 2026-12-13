from next import *
def solve(c,j,ang=65,yaw=0):
 g,b=np.deg2rad([ang,yaw])
 u=np.array([np.cos(b),np.sin(b),0]);v=np.array([np.sin(b)*np.sin(g),-np.cos(b)*np.sin(g),-np.cos(g)])
 def err(x):
  q[ii]=x;update();t=tip(a);R=t.rotation
  return np.r_[t.translation-c,.16*R[2,0],.043*(R[:,0]-u),.051*(R[:,2]-v),.009*(x-j)]
 r=least_squares(err,np.clip(j,model.lowerPositionLimit[ii]+.04,model.upperPositionLimit[ii]-.04),bounds=(model.lowerPositionLimit[ii]+.04,model.upperPositionLimit[ii]-.04))
 return r.x
def path(n,cs):
 j=read(n)
 for c in cs:
  k=solve(c[:3],j,*c[3:])
  print('goal',k)
  for x in np.linspace(j,k,4):
   q[ii]=x;update();t=tip(a);print(t.translation,t.rotation[:,2],round(t.rotation[2,0],3))
  j=k
if __name__=='__main__':path('tilt',[[.14,-.42,.58,60],[.135,-.43,.66,70],[.12,-.43,.737,75],[.02,-.45,.74,75,-10],[-.075,-.466,.74,75,-20],[-.075,-.466,.62,67,-20]])
