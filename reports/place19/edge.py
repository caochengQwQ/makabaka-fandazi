from tube_check import *
def ray(u,v):
 x=(u-653.6)/907;y=(v-375.5)/907
 return np.array([-x,(y-1)/2**.5,-(y+1)/2**.5])
o=np.array([0,-.108275,1.010])
def point(u,v,z):
 r=ray(u,v);return o+r*((z-o[2])/r[2])
cap=point(120,609,.426);end=point(292,490,.426);edge=point(75,609,.41)
print('nominal',cap,end,edge,'edge gap',cap[0]-edge[0])
for a in arms:
 ii=armidx(a);update();s=frame(a+'_shoulder_roll_link').translation.copy()
 print(a,s)
 for f in [0,.25,.5,.75,1]:
  c=cap*(1-f)+end*f+[.06,.018,.029];print(f,c,np.linalg.norm(c-s))
