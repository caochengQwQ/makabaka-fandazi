from carry import *
import sys
j=np.array([float(x) for x in [l for l in open("reports/straw/run.log") if l.startswith("feedback ")][-1].split()[4:11]])
print('start',j,report(j)[:6])
for arg in sys.argv[1:]:
 c=json.loads(arg)
 if len(c)==3:
  R=tip(a).rotation.copy();p=tip(a).translation+c
  def err(x):
   q[ii]=x;update();t=tip(a)
   return np.r_[t.translation-p,.085*(t.rotation-R).ravel(),.006*(x-j)]
  k=least_squares(err,j,bounds=(model.lowerPositionLimit[ii]+.018,model.upperPositionLimit[ii]-.018)).x
 else:k=solve(c[:3],j,*c[3:])
 print('goal',json.dumps(k.round(5).tolist()),report(k)[:8]);j=k
