"""Passenger-car access and maneuver policy for a bounded trip horizon."""
from collections import defaultdict
from datetime import timedelta
import re

DAY = {name: number for number, name in enumerate(("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"))}
SCHEDULE = re.compile(r"(?:(Mo|Tu|We|Th|Fr|Sa|Su)(?:-(Mo|Tu|We|Th|Fr|Sa|Su))?\s+)?(\d\d?):(\d\d)-(\d\d?):(\d\d)")
MODES = ("motorcar", "motor_vehicle", "vehicle", "access")
PUBLIC = {"yes", "designated", "permissive", "official"}
DEFAULT_SPEEDS = {"motorway": 75, "motorway_link": 35, "trunk": 55, "primary": 40,
                  "secondary": 35, "tertiary": 30, "residential": 25, "service": 15, "living_street": 12}
HORIZON_MINUTES = 120


class TripRules:
    def __init__(self, departure):
        # Advance UTC instants before projecting to local time across DST transitions.
        from datetime import timezone
        utc = departure.astimezone(timezone.utc).replace(second=0, microsecond=0)
        self.minutes = [(moment.weekday(), moment.hour * 60 + moment.minute)
                        for i in range(HORIZON_MINUTES + 2)
                        for moment in [(utc + timedelta(minutes=i)).astimezone(departure.tzinfo)]]
        self.checked = {}

    def possible(self, expression):
        if expression not in self.checked:
            self.checked[expression] = self._possible(expression.strip())
        return self.checked[expression]

    def _possible(self, expression):
        last_days = (0, 6)
        for part in expression.strip("()").split(","):
            match = SCHEDULE.fullmatch(part.strip())
            if not match:
                return True
            first, last, hour1, minute1, hour2, minute2 = match.groups()
            if first:
                last_days = (DAY[first], DAY[last or first])
            hours = (int(hour1), int(hour2))
            mins = (int(minute1), int(minute2))
            if hours[0] > 23 or hours[1] > 24 or max(mins) > 59 or (hours[1] == 24 and mins[1]):
                return True
            start, end = [hour * 60 + minute for hour, minute in zip(hours, mins)]
            def applies(day):
                return (day - last_days[0]) % 7 <= (last_days[1] - last_days[0]) % 7
            for day, minute in self.minutes:
                if start < end and start <= minute < end and applies(day):
                    return True
                if start >= end and ((minute >= start and applies(day)) or (minute < end and applies((day - 1) % 7))):
                    return True
        return False

    def values(self, value):
        # Unrecognized formatting is conservatively active.
        for part in value.split(";"):
            setting, sep, condition = part.partition("@")
            if not sep or self.possible(condition):
                yield setting.strip()


def numeric_speed(value):
    match = re.fullmatch(r"([1-9][0-9]{0,2})(?:\s*(mph|km/h|kph))?", value.strip())
    if not match:
        return None
    return min(130, int(match[1]) * (1.609344 if match[2] == "mph" else 1))


def edge_speed(tags, direction, posted, trip):
    """Effective km/h or None if passenger-car use cannot be established."""
    side = "forward" if direction == 1 else "backward"
    access = next((tags[key] for mode in MODES for key in (f"{mode}:{side}", mode) if key in tags), "yes")
    if access not in PUBLIC or tags.get("hov") in {"designated", "only", "yes"}:
        return None
    for key, value in tags.items():
        parts = key.split(":")
        if parts[-1] != "conditional" or ("forward" in parts and side != "forward") or ("backward" in parts and side != "backward"):
            continue
        if parts[0] in MODES and any(setting not in PUBLIC for setting in trip.values(value)):
            return None
        if parts[0] == "oneway" and not set(parts[1:-1]).difference({"motorcar", "motor_vehicle", "vehicle", "forward", "backward"}):
            for setting in trip.values(value):
                if setting not in {"yes", "no", "1", "0", "-1", "true", "false"}:
                    return None
                if (setting in {"yes", "1", "true"} and direction == -1) or (setting == "-1" and direction == 1):
                    return None
        if parts[0] == "restriction" and any(trip.values(value)):
            return None
    default_direction = "yes" if (tags.get("junction") in {"roundabout", "circular"}
                                  or tags.get("highway") == "motorway") else "no"
    extra_direction = next((tags[key] for key in ("oneway:motorcar", "oneway:motor_vehicle", "oneway:vehicle", "oneway")
                            if key in tags), default_direction)
    if (extra_direction in {"yes", "1", "true"} and direction == -1) or (extra_direction == "-1" and direction == 1):
        return None
    if extra_direction not in {"yes", "1", "true", "-1", "no", "0", "false"}:
        return None
    speed = min(posted or DEFAULT_SPEEDS.get(tags.get("highway"), 22), 130)
    for key, value in tags.items():
        parts = key.split(":")
        if parts[0] != "maxspeed" or parts[-1] != "conditional" or set(parts[1:-1]).difference(
                {"motorcar", "motor_vehicle", "vehicle", side}):
            continue
        for setting in trip.values(value):
            cap = numeric_speed(setting)
            if cap is None:
                return None
            speed = min(speed, cap)
    return speed


def blocked_barrier(tags, trip):
    kind = tags.get("barrier")
    access = next((tags[key] for key in MODES if key in tags), None)
    if any(any(v not in PUBLIC for v in trip.values(tags[f"{key}:conditional"])) for key in MODES if f"{key}:conditional" in tags):
        return True
    if access is not None and access not in PUBLIC:
        return True
    if kind in {"entrance", "toll_booth", "sally_port"}:
        return False
    return not (kind in {"gate", "lift_gate", "swing_gate", "sliding_gate"} and access in PUBLIC)


def relation_modes(tags, trip):
    """Active turn rules, including conservative handling of unresolved exceptions."""
    excluded = set(re.split(r"[;, ]+", tags.get("except", "")))
    if excluded & {"motorcar", "motor_vehicle", "vehicle"}:
        return ()
    values = []
    for mode in ("motorcar", "motor_vehicle", "vehicle", ""):
        key = "restriction" + (":" + mode if mode else "")
        if key + ":conditional" in tags:
            values.extend(trip.values(tags[key + ":conditional"]))
        if key in tags:
            values.append(tags[key].split("@")[0].strip())
            break
    return tuple(set(values))
