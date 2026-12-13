from pre import *
def ik(c,seed=grab):
 q[ii]=grab;update();R=tip(a).rotation.copy()
 def err(j):
  q[ii]=j;update();t=tip(a)
  return np.r_[t.translation-c,.1*(t.rotation-R).ravel(),.002*(j-seed)]
 r=least_squares(err,seed,bounds=(model.lowerPositionLimit[ii]+.025,model.upperPositionLimit[ii]-.025))
 return r.x
look=ik([.086,-.397,.535])
if __name__=='__main__':
 print('look',look,report(look))
 for j,k in [(mid,high),(high,look),(mid,look)]:
  for x in np.linspace(j,k,5):print(report(x)[:8])
