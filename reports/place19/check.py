from tube_check import *
a='left'; ii=armidx(a);fingers(a,.03)
for j in [[-.7186,-1.3495,-.6125,-.5904,1.0439,.6771,.3931],[-.7397,-1.3833,-.8687,-.3937,1.1131,.1555,.2351],[-1.4968,-1.4915,-1.5287,-.533,-1.4565,-.2982,.0286],[-1.2503,-1.5508,-1.5508,-.5,-1.5491,-.0666,-.0594]]:
 q[ii]=j;update();t=tip(a);print(t)
 p=points('left_wrist_pitch_link')
 if t.translation[2]<.5:
  mask=(p[:,1]<-.39)&(p[:,1]>-.55)
  p=p[mask];dist=np.hypot(p[:,0]-.085+.04*(p[:,1]+.398),p[:,2]-.426);print(p[dist.argmin()],dist.min())
