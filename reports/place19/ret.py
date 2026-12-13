from dual import *
j=read("back3");tree=cKDTree(shape(b));h=high.copy();h[3]=-2.05
def sweep3(j,k):
 vals=[]
 for x in np.linspace(j,k,26):
  q[ii]=x;update();p=shape(a)
  vals.append([np.maximum(p[:,2]-.438,p[:,1]+.26).min(),tree.query(p)[0].min(),np.maximum(p[:,2]-.612,np.linalg.norm(p[:,:2]-[-.053,-.448],axis=1)-.065).min(),p[:,2].min()])
 print(k,np.min(vals,axis=0),tip(a).translation)
for k in [h,mid,[.378,-1.09,.065,-.824,.52,.038,-.01],[.06,-1.49,.27,-.23,.23,.11,-.02]]:
 sweep3(j,k);j=k
