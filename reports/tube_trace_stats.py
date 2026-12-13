import sys,csv,numpy as np
from collections import defaultdict
samples=defaultdict(list)
with open(sys.argv[1]) as f:
 for row in csv.DictReader(f):
  samples[row['topic']].append([float(row[k] or 'nan') for k in ('wall','mono','stamp','pitch','roll')])
# Compare only the fixed test window, including preflight and post-stop.
for k in samples: samples[k]=[row for row in samples[k] if 1797064145 <= row[0] <= 1797064210]
for key,data in samples.items():
 t,m,s,p,r=np.array(data).T
 print(key,len(t),'max interval ms, source ms, delay ms',np.round([max(np.diff(m))*1000,max(np.diff(s))*1000,max(t-s)*1000],2))
 for i in np.where((np.diff(m)>.09)|(np.diff(s)>.09))[0][:8]:
  print(t[i],round(m[i+1]-m[i],4),round(s[i+1]-s[i],4))
 if key in ('command','joint'):
  take=(t>1797064175.2)&(t<1797064189)
  if any(take):print('pitch/roll min median max',np.percentile(np.array([p[take],r[take]]),[0,50,100],axis=1))
