exec(open('reports/beaker/current/ik.py').read().split('for xy in')[0])
a='right';c=np.array([-.175,-.401,.46]);right=fit(a,c)
q[armidx("left")]=left[-1];q[armidx("right")]=right[-1];update()
print('joints',left[-1],right[-1])
for a in arms:
 print(a,'lowest point',shape(a)[:,2].min())
 for n in surfs[a]:
  p=points(n)
  if a=='right':
   for z0,z1,radius in [(.416,.45,.04),(.45,.485,.043),(.485,.515,.046)]:
    low=p[(p[:,2]>=z0)&(p[:,2]<z1)]
    if len(low):
     distance=np.linalg.norm(low[:,:2]-c[:2],axis=1)-radius
     print(n,'cup height',z0,'min clearance mm',round(distance.min()*1000,1))
  else:
   origin=np.array([.071,-.395,.423]);t=(p-origin)@axis
   dist=np.linalg.norm((p-origin)-np.outer(t,axis),axis=1)
   for b,e,r in [(-.095,.035,.016),(.035,.067,.021)]:
    s=dist[(t>=b)&(t<e)]
    if len(s): print(n,'tube segment',b,'gap mm',round(1000*(s.min()-r),1))
