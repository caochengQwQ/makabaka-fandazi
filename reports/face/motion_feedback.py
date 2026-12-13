"""Track visible motion from successive MCP joint-state samples."""

from math import isfinite


def finite_number(value):
    return type(value) in (int, float) and abs(value) < 1e6 and isfinite(value)


class MotionFeedback:
    def __init__(self):
        self.previous = None
        self.last_active = None
        self.side = "both"
        self.gripper = False

    def update(self, result, now):
        """Return (moving, side, gripper, settled) for the current sample."""
        age = result.get("age_s")
        joints = result.get("joints")
        if not result.get("ok") or not isinstance(joints, dict) or (
            age is not None and (not finite_number(age) or not 0 <= age <= .6)
        ):
            self.previous = self.last_active = None
            return False, "both", False, False

        positions = {}
        for name, joint in joints.items():
            if not name.startswith(("left_", "right_")):
                continue
            position = joint.get("position") if isinstance(joint, dict) else joint
            if finite_number(position):
                positions[name] = position
        previous = self.previous
        self.previous = (now, positions)
        if previous is None or not .08 <= now - previous[0] <= 1.5:
            self.last_active = None
            return False, "both", False, False
        shared = positions.keys() & previous[1].keys()
        if not shared:
            self.last_active = None
            return False, "both", False, False

        moving_sides = set()
        arm_motion = False
        elapsed = now - previous[0]
        hysteresis = .7 if self.last_active is not None else 1.0
        for name in shared:
            gripper = "gripper" in name
            threshold = .003 if gripper else .045
            if abs(positions[name] - previous[1][name]) / elapsed >= threshold * hysteresis:
                moving_sides.add(name.partition("_")[0])
                arm_motion |= not gripper
        if moving_sides:
            self.last_active = now
            self.side = next(iter(moving_sides)) if len(moving_sides) == 1 else "both"
            self.gripper = not arm_motion
        elif self.last_active is not None and now - self.last_active >= .8:
            self.last_active = None
            return False, self.side, self.gripper, True
        return self.last_active is not None, self.side, self.gripper, False
