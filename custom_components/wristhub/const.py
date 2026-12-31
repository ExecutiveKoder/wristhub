"""What a child's watch can ever do.

Anything not listed here is impossible for a child, whatever a parent selects.
"""

from math import isfinite

DOMAIN = "wristhub"
VERSION = "2.1.0"
CONF_PORT = "port"
DEFAULT_PORT = 8124
COLORS = ("purple", "blue", "pink", "amber", "teal", "coral")


def _num(low, high):
    def check(value):
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and isfinite(value)
            and low <= value <= high
        )

    return check


def _word(value):
    return isinstance(value, str) and 0 < len(value) <= 40


def _rgb(value):
    return isinstance(value, list) and len(value) == 3 and all(map(_num(0, 255), value))


_PERCENT = _num(0, 100)

# domain -> service -> the only data keys accepted, each with its check
SERVICES = {
    "light": {
        "turn_on": {"brightness_pct": _PERCENT, "color_temp_kelvin": _num(1000, 12000), "rgb_color": _rgb},
        "turn_off": {},
    },
    "switch": {"turn_on": {}, "turn_off": {}},
    "input_boolean": {"turn_on": {}, "turn_off": {}},
    "fan": {"turn_on": {}, "turn_off": {}, "set_percentage": {"percentage": _PERCENT}},
    "cover": {
        "open_cover": {}, "close_cover": {}, "stop_cover": {},
        "set_cover_position": {"position": _PERCENT},
    },
    "climate": {"set_temperature": {"temperature": _num(-50, 150)}, "set_hvac_mode": {"hvac_mode": _word}},
    "media_player": {
        "media_play_pause": {}, "media_next_track": {}, "media_previous_track": {},
        "volume_set": {"volume_level": _num(0, 1)},
    },
    "lock": {"lock": {}, "unlock": {}},
    "scene": {"turn_on": {}},
    "script": {"turn_on": {}},
    "button": {"press": {}},
    "input_button": {"press": {}},
    "vacuum": {"start": {}, "stop": {}, "return_to_base": {}},
    "sensor": {},
    "binary_sensor": {},
}

# Never switched on just because the room is. A parent must pick each one.
_SENSITIVE_DOMAINS = {"lock", "climate", "scene", "script", "button", "input_button"}
# A script, button or relay with one of these icons works a door, so it is treated as one.
_DOOR_DOMAINS = {"cover", "script", "scene", "button", "input_button", "switch"}
_DOORS = ("garage", "gate", "door")
_SENSITIVE_SWITCHES = {"outlet"}


def door_kind(domain, attributes):
    """Return "garage", "gate" or "door" for anything that opens one, else None."""
    if domain not in _DOOR_DOMAINS:
        return None
    # The icon comes first: "mdi:garage-open-variant" is a garage, "mdi:doorbell" is not a door.
    word = str(attributes.get("icon") or "").partition(":")[2].split("-")[0]
    if word in _DOORS:
        return word
    if domain == "cover" and attributes.get("device_class") in _DOORS:
        return attributes["device_class"]
    # Many garage doors are set up without either, so a plain name counts too.
    name = str(attributes.get("friendly_name") or "").casefold().strip()
    return "garage" if name.endswith(("garage door", "garage doors")) else None


def is_sensitive(domain, attributes):
    """Return True for anything that needs its own decision."""
    return (
        domain in _SENSITIVE_DOMAINS
        or door_kind(domain, attributes) is not None
        or (domain == "switch" and attributes.get("device_class") in _SENSITIVE_SWITCHES)
    )


# Camera and artwork links carry access tokens, so attributes are an allow-list.
ATTRIBUTES = (
    "friendly_name", "device_class", "unit_of_measurement", "supported_features",
    "brightness", "supported_color_modes", "color_temp_kelvin", "min_color_temp_kelvin",
    "max_color_temp_kelvin", "rgb_color", "current_position", "percentage", "percentage_step",
    "temperature", "current_temperature", "min_temp", "max_temp", "target_temp_step",
    "hvac_modes", "volume_level", "media_title", "code_format", "code_arm_required",
    "options", "min", "max", "step", "humidity", "min_humidity", "max_humidity",
    "target_temp_low", "target_temp_high",
)

# What a watch with full access shows.
FULL_DOMAINS = frozenset(SERVICES) | {
    "alarm_control_panel", "automation", "camera", "group", "humidifier", "input_number", "input_select",
    "lawn_mower", "number", "person", "remote", "select", "siren", "valve", "water_heater", "weather",
}

# A request names one device. These would let it reach others.
TARGET_KEYS = {"entity_id", "device_id", "area_id", "floor_id", "label_id"}
