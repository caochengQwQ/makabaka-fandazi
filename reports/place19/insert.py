from carry import *
j=read('enter3')
for c in [[-.055,-.446,.629,43,-22],[-.055,-.451,.61,40,-22],[-.055,-.459,.591,37,-22],[-.055,-.465,.573,35,-22]]:
 j=solve(c[:3],j,*c[3:]);q[ii]=j;update();t=tip(a)
 p=shape(a);v=np.maximum(np.linalg.norm(p[:,:2]-[-.065,-.47],axis=1)-.051,p[:,2]-.54)
 print(j,t.translation,t.rotation[:,2],v.min(),p[v.argmin()])
