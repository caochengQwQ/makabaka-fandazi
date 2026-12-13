from tube_check import *
a='left'
ii=armidx(a)
home=np.array([.026,-1.548,-.108,-.066,.714,-.248,-.133])
mid=np.array([.71,-.67,-.16,-1.45,.83,-.04,0])
demo=np.array([.608,-.54,-.166,-2.011,.894,-.042,.005])
def path(x,y):
 for f in np.linspace(0,1,6):
  q[ii]=x*(1-f)+y*f;update()
  p=shape(a)
  print(round(f,2),tip(a).translation,p.min(0),p.max(0))
if __name__=='__main__':
 path(home,mid);path(mid,demo)
 for z in [.55,.51,.48,.456]:
  v=test(a,[.14,-.43,z],.56,0,.69,seed=[-.82,-1.45,0,-.45,.5,.38,.6])
  print(z,v[:4])
