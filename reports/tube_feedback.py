import rclpy,time,numpy as np
from sensor_msgs.msg import JointState
from rclpy.qos import qos_profile_sensor_data
rclpy.init()
n=rclpy.create_node('tube_feedback_check')
obs=[]
def cb(m):
 t=time.time()
 obs.append((t,m.header.stamp.sec+1e-9*m.header.stamp.nanosec,list(m.position)))
sub=n.create_subscription(JointState,'/joint_states',cb,qos_profile_sensor_data)
end=time.monotonic()+35
while time.monotonic()<end:rclpy.spin_once(n,timeout_sec=.1)
t,s,p=map(np.array,zip(*obs))
print("gaps",[(round(t[i]-t[0],3),round(t[i+1]-t[i],3),round(s[i+1]-s[i],3)) for i in np.where((np.diff(t)>.1)|(np.diff(s)>.1))[0]])
print(len(t),np.ptp(p,axis=0))
for label,x in [('arrival',np.diff(t)),('stamp',np.diff(s)),('age',t-s)]:
 print(label,np.percentile(x,[0,50,99,100]),'over120ms',sum(x>.12))
n.destroy_node();rclpy.shutdown()
