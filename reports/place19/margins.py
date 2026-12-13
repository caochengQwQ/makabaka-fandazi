from tube_check import *
a='left';fingers(a,.027);update();t=tip(a)
p=(points('left_wrist_pitch_link')-t.translation)@t.rotation
for ang in range(15,76,5):
 g=np.deg2rad(ang);s,c=np.sin(g),np.cos(g)
 u,v,w=p.T; w=w+.004
 along=v*c+w*s;up=v*s-w*c
 radial=np.hypot(u,up)
 print(ang,'tube gap, table, cup at 25mm above bottom, radial to wall at rim (mm)',np.round(1000*np.array([radial[(along>-.01)&(along<.15)].min()-.019,up.min()+.019,np.maximum(.575-along-.512,radial-.05).min(),radial[along>.063].min()-.05 if along.max()>.063 else .1]),1))
