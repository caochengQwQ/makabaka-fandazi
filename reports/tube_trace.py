"""Passive, bounded ROS timing trace. No publishers or service calls."""
import rclpy,time,sys,csv,pathlib
from sensor_msgs.msg import JointState
from control_msgs.msg import DynamicJointState
from move_msgs.msg import MoveStatus
from robstride_msgs.msg import JointCommand
from rclpy.qos import qos_profile_sensor_data
rclpy.init()
n=rclpy.create_node('tube_passive_trace')
out=pathlib.Path(__file__).with_name('tube_trace_'+str(int(time.time()))+'.csv')
print(out,flush=True)
with out.open('w') as f:
 w=csv.writer(f)
 w.writerow(['wall','mono','stamp','topic','pitch','roll','mode'])
 def record(m,k):
  wall=time.time()
  mono=time.monotonic()
  h=m.header.stamp
  p={}
  if k in ['joint','command']:
   p=dict(zip(m.name if k=='joint' else m.joint_names,m.position))
  w.writerow([wall,mono,h.sec+h.nanosec*1e-9,k,p.get('right_shoulder_pitch'),p.get('right_shoulder_roll'),getattr(m,'state_name','')])
 for kind,typ,topic in [('joint',JointState,'/joint_states'),('dynamic',DynamicJointState,'/dynamic_joint_states'),('move',MoveStatus,'/lite_move_controller/status'),('command',JointCommand,'/tracking_controller/command')]:
  n.create_subscription(typ,topic,lambda m,k=kind:record(m,k),qos_profile_sensor_data)
 end=time.monotonic()+float(sys.argv[1])
 while time.monotonic()<end:
  rclpy.spin_once(n,timeout_sec=.1)
n.destroy_node();rclpy.shutdown()
