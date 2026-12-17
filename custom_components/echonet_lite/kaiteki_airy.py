"""Kaiteki Airy vendor properties observed on the two installed units."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pyhems import NodeState

MANUFACTURER = 0x000088
INDICATORS = 0xF0
ZONE_CONFIG = 0xF1
SCHEDULE_EPCS = frozenset({0xF4, 0xF5})
TEMPERATURES = 0xFA
ZONE_EPCS = frozenset({ZONE_CONFIG, TEMPERATURES})

# Installation-specific. Both units report three populated slots, including
# the two-zone unit. Equal readings alone do not identify a duplicate slot.
ZONES = {"YC-5649SX": "AB", "YC-4049SX": "ABC"}
MIN_TEMP = 18
MAX_TEMP = 30
SLOT_SIZE = 7
OPERATION = {0x30: "停止", 0x31: "通常運転", 0x32: "キープ運転"}


def zone_labels(node: NodeState) -> str:
    if (
        node.eoj.class_code != 0x0130
        or node.manufacturer_code != MANUFACTURER
        or ZONE_CONFIG not in node.get_epcs
    ):
        return ""
    return ZONES.get(node.product_code or "", "")


def valid_config(data: bytes, count: int) -> bool:
    """Reject partial frames and unrecognized operation flags."""
    return len(data) == 28 and all(
        data[i * SLOT_SIZE] in OPERATION for i in range(count)
    )


def target(data: bytes, index: int) -> int | None:
    """Decode the setpoint in the second byte of a zone slot."""
    if not valid_config(data, index + 1):
        return None
    value = data[index * SLOT_SIZE + 1]
    return value if 0 < value <= 50 else None


def measured(data: bytes, index: int) -> int | None:
    """Decode indoor temperature, ignoring unused slots."""
    if len(data) != 7 or data[index] == 0xFF:
        return None
    return int.from_bytes(data[index : index + 1], signed=True)


def with_target(data: bytes, model: str, index: int, temperature: float) -> bytes:
    """Patch one byte of a fresh configuration, retaining all other slots."""
    zones = ZONES.get(model, "")
    if not 0 <= index < len(zones) or not valid_config(data, len(zones)):
        raise ValueError("Invalid Kaiteki Airy configuration")
    if target(data, index) is None:
        raise ValueError("Unknown Kaiteki Airy setpoint")
    if not MIN_TEMP <= temperature <= MAX_TEMP or temperature != int(temperature):
        raise ValueError("Invalid Kaiteki Airy temperature")
    result = bytearray(data)
    result[index * SLOT_SIZE + 1] = int(temperature)
    # On this installation, changing B on AiSEG3 moved both setpoints
    # (offsets 8 and 15) together. Preserve each slot's other six bytes.
    if model == "YC-5649SX" and index == 1:
        result[2 * SLOT_SIZE + 1] = int(temperature)
    return bytes(result)


def supports_cleaning(node: NodeState) -> bool:
    """Limit decoding to the two known home air conditioners."""
    return (
        node.eoj.class_code == 0x0130
        and node.manufacturer_code == MANUFACTURER
        and node.product_code in ZONES
        and INDICATORS in node.get_epcs
    )


def cleaning_required(data: bytes) -> bool | None:
    """The third byte changed from 31 to 30 on an AiSEG3 reset."""
    if len(data) != 4 or data[2] not in (0x30, 0x31):
        return None
    return data[2] == 0x31


def timer(data: bytes, index: int) -> int | None:
    """Return 0 for off, or the active recommended timer number."""
    if not valid_config(data, index + 1):
        return None
    value = data[index * SLOT_SIZE + 6] - 0x30
    return value if 0 <= value <= 3 else None


def with_timer(data: bytes, model: str, index: int, number: int) -> bytes:
    """Change only the recommended timer selection, preserving the schedule."""
    zones = ZONES.get(model, "")
    if not 0 <= index < len(zones) or not valid_config(data, len(zones)):
        raise ValueError("Invalid Kaiteki Airy configuration")
    slots = (1, 2) if model == "YC-5649SX" and index == 1 else (index,)
    result = bytearray(data)
    for slot in slots:
        if timer(data, slot) is None or number not in range(4):
            raise ValueError("Invalid Kaiteki Airy timer")
        result[slot * SLOT_SIZE + 6] = 0x30 + number
    return bytes(result)


def estimated_humidity(data: bytes) -> int | None:
    """Tentative interpretation of FA[4], observed at 44 and 45."""
    return data[4] if len(data) == 7 and data[4] <= 100 else None


def _clock(slot: int, compact: bool) -> str:
    if compact:
        return str(slot // 2 * 100 + slot % 2 * 30).zfill(3)
    return f"{slot // 2:02d}:{slot % 2 * 30:02d}"


def normal_hours(day: bytes, *, compact: bool = False) -> str:
    """F4[1] FC -> C0 cleared 05:00 through 06:30, LSB first."""
    mask = int.from_bytes(day, "little")
    periods = []
    start = None
    # Bit 48 is always zero and closes a run ending at midnight.
    for slot in range(49):
        if mask & (1 << slot):
            if start is None:
                start = slot
        elif start is not None:
            periods.append(f"{_clock(start, compact)}-{_clock(slot, compact)}")
            start = None
    if not periods:
        return "終日キープ"
    if not compact:
        return "、".join(periods)
    # Up to 24 alternating runs must fit Home Assistant's 255-character state.
    text = ", ".join(periods)
    return text if len(text) <= 255 else ",".join(periods)


def schedules(data: bytes) -> list[list[str]]:
    """Four groups of three daily timers. Group assignments are provisional."""
    if len(data) != 72:
        return []
    return [
        [normal_hours(day) for day in timer_days(data, group)] for group in range(1, 5)
    ]


# Provisional installation mapping, matching deploy/airy-zones.yaml.
# Values are (property, one-based group).
ZONE_SCHEDULES = {"A": (0xF4, 1), "B": (0xF4, 3), "C": (0xF5, 1)}


def timer_days(data: bytes, group: int) -> tuple[bytes, ...]:
    """Extract three 48-bit days from a complete property."""
    if len(data) != 72 or not 1 <= group <= 4:
        return ()
    start = (group - 1) * 18
    return tuple(data[i : i + 6] for i in range(start, start + 18, 6))


def selected_hours(data: bytes, group: int, selected: int | None) -> str | None:
    """Format only the active timer, preserving disabled and unknown states."""
    if selected == 0:
        return "無効"
    days = timer_days(data, group)
    if selected is None or not 1 <= selected <= len(days):
        return None
    return normal_hours(days[selected - 1], compact=True)
