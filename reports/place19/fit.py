from tube_check import *
def ray(u,v):
 x=(u-653.6)/907;y=(v-375.5)/907
 return np.array([-x,(y-1)/2**.5,-(y+1)/2**.5])
o=np.array([0,-.108275,1.010])
def point(u,v,z):
 r=ray(u,v);return o+r*((z-o[2])/r[2])
for u,v,z in [(540,506,.425),(529,680,.427),(831,574,.416),(843,495,.511)]:print(point(u,v,z))
for a in arms:
 fingers(a,.023);update();t=tip(a)
 for n in surfs[a]:
  if 'finger_left' in n:
   f=(points(n)-t.translation)@t.rotation
   print(n, f.min(0),f.max(0))
   for l,h in [(1,2),(0,2)]:
    p=f[:,[l,h]];print((p[ConvexHull(p).vertices]*1000).round(1)[::max(1,len(ConvexHull(p).vertices)//12)])
