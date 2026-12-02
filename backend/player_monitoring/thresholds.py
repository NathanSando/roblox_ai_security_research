import math


def validate_limits(limits):
    if limits is None:
        return None  # Collectors created before these settings remain supported.
    if not isinstance(limits, dict):
        raise ValueError("Monitoring limits must be an object.")
    for key in ("max_speed", "max_rotation_speed", "duration"):
        value = limits.get(key)
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            raise ValueError("Monitoring limits must be positive finite numbers.")
    if limits["duration"] > 120:
        raise ValueError("Violation duration must be at most 120 seconds.")
    return {key: limits[key] for key in ("max_speed", "max_rotation_speed", "duration")}


def rotation_distance(before, after):
    # Roblox ToOrientation uses YXZ Euler angles. Quaternion distance avoids
    # false jumps at +/- pi and measures the shortest orientation change.
    def quaternion(v):
        sx, sy, sz = (math.sin(v[a] / 2) for a in ("x", "y", "z"))
        cx, cy, cz = (math.cos(v[a] / 2) for a in ("x", "y", "z"))
        return (cy*sx*cz + sy*cx*sz, sy*cx*cz - cy*sx*sz,
                cy*cx*sz - sy*sx*cz, cy*cx*cz + sy*sx*sz)
    dot = abs(sum(a*b for a, b in zip(quaternion(before), quaternion(after))))
    return math.degrees(2 * math.acos(min(1, dot)))


def threshold_events(samples, limits):
    if not limits:
        return []
    events = []
    for field, key, units in (("position", "max_speed", "studs/s"), ("rotation", "max_rotation_speed", "degrees/s")):
        elapsed, start, peak = 0, None, 0
        for before, after in zip(samples, samples[1:]):
            dt = after["timestamp"] - before["timestamp"]
            old, new = before["values"].get(field), after["values"].get(field)
            valid = (0 < dt <= 5 and after["sequence"] == before["sequence"] + 1
                     and before["character_generation"] == after["character_generation"]
                     and isinstance(old, dict) and isinstance(new, dict))
            if not valid:
                elapsed, start, peak = 0, None, 0
                continue
            distance = (math.dist([old[a] for a in ("x", "y", "z")], [new[a] for a in ("x", "y", "z")])
                        if field == "position" else rotation_distance(old, new))
            speed = distance / dt
            if speed <= limits[key]:
                elapsed, start, peak = 0, None, 0
                continue
            if start is None:
                start = before
            previous_elapsed = elapsed
            elapsed += dt
            peak = max(peak, speed)
            if previous_elapsed < limits["duration"] <= elapsed:
                events.append({"before": start["sequence"], "after": after["sequence"], "field": field,
                    "before_time": start["timestamp"], "after_time": after["timestamp"],
                    "before_value": start["values"][field], "after_value": new,
                    "limit": limits[key], "peak_speed": peak, "duration": elapsed, "units": units,
                    "explanation": f"{field.title()} speed exceeded {limits[key]:g} {units} for {elapsed:g} seconds (peak {peak:.1f})."})
    return events
