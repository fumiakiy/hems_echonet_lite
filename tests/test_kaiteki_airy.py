"""Kaiteki Airy zone discovery and read-modify-write behavior."""

import asyncio
from collections import defaultdict
from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant.exceptions import HomeAssistantError
from pyhems import EOJ, NodeState, Property

from custom_components.echonet_lite import binary_sensor, button, select, sensor, switch
from custom_components.echonet_lite import kaiteki_airy as airy
from custom_components.echonet_lite.catalog import monitored_epcs_for
from custom_components.echonet_lite.climate import _climates

LDK = bytes.fromhex(
    "31 19 41 30 00 00 30 31 17 41 30 00 00 30 31 17 41 30 00 00 30 00 00 00 00 00 00 00"
)
ROOM = bytes.fromhex(
    "31 17 41 30 00 00 30 31 18 41 30 00 00 30 31 1a 41 30 00 00 30 00 00 00 00 00 00 00"
)


def device(
    model, config, temperatures, manufacturer=0x88, writable=True, schedules=False
):
    node = NodeState(
        eoj=EOJ(0x013001),
        properties={0xF1: config, 0xFA: bytes.fromhex(temperatures)},
        node_id="test",
        manufacturer_code=manufacturer,
        get_epcs=frozenset({0xF0, 0xF1, 0xFA})
        | (airy.SCHEDULE_EPCS if schedules else frozenset()),
        set_epcs=frozenset({0xF0, 0xF1}) if writable else frozenset(),
        inf_epcs=frozenset({0xF1}),
        poll_epcs=frozenset({0xFA}),
        fast_poll_epcs=frozenset(),
        product_code=model,
        serial_number=None,
    )
    coordinator = Mock()
    coordinator.device_info_cache = {}
    coordinator.last_airy_timers = {}
    coordinator.property_locks = defaultdict(asyncio.Lock)
    return coordinator, node


def climates(*args, **kwargs):
    return _climates(*device(*args, **kwargs))


def test_zones():
    assert airy.ZONE_EPCS <= monitored_epcs_for(0x0130, 0x88)
    _, a, b = climates("YC-5649SX", LDK, "1a 17 17 ff 2b 07 08")
    assert [z.native_target_temperature for z in (a, b)] == [25, 23]
    assert [z.native_current_temperature for z in (a, b)] == [26, 23]
    _, a, b, c = climates("YC-4049SX", ROOM, "17 18 1a ff 2d 09 08")
    assert [z.native_target_temperature for z in (a, b, c)] == [23, 24, 26]
    assert [z.native_current_temperature for z in (a, b, c)] == [23, 24, 26]
    assert len({z.unique_id for z in (a, b, c)}) == 3
    assert len(climates("other", ROOM, "")) == 1
    assert len(climates("YC-4049SX", ROOM, "", manufacturer=0)) == 1


async def test_serialized_writes_use_live_config():
    _, _, b, c = climates("YC-4049SX", ROOM, "")
    live = bytearray(ROOM)
    live[1] = 22
    live[-1] = 0xAA

    async def read(*args, **kwargs):
        return [Property(epc=0xF1, edt=bytes(live))]

    async def write(epc, data):
        assert epc == 0xF1
        await asyncio.sleep(0)
        live[:] = data

    b.coordinator.config_entry.runtime_data.client.get = read
    b._send_property = c._send_property = write
    expected = live.copy()
    expected[8] = 25
    expected[15] = 27
    await asyncio.gather(
        b.async_set_temperature(temperature=25),
        c.async_set_temperature(temperature=27),
    )
    assert live == expected


@pytest.mark.parametrize("data", [b"", ROOM[:-1], bytes(28)])
async def test_invalid_live_data_prevents_writes(data):
    _, _, b = climates("YC-5649SX", LDK, "")
    b.coordinator.config_entry.runtime_data.client.get = AsyncMock(
        return_value=[Property(epc=0xF1, edt=data)]
    )
    b._send_property = AsyncMock()
    with pytest.raises(HomeAssistantError):
        await b.async_set_temperature(temperature=24)
    b._send_property.assert_not_awaited()


def test_ldk_matches_aiseg_b_change():
    after = bytes.fromhex(
        "31 19 41 30 00 00 30 31 18 41 30 00 00 30 31 18 41 30 00 00 30 00 00 00 00 00 00 00"
    )
    assert airy.with_target(LDK, "YC-5649SX", 1, 24) == after
    assert airy.with_target(after, "YC-5649SX", 1, 23) == LDK
    assert airy.with_target(LDK, "YC-5649SX", 0, 24)[7:] == LDK[7:]
    assert airy.with_target(ROOM, "YC-4049SX", 1, 25)[14:] == ROOM[14:]


def test_invalid_zone_or_temperature():
    with pytest.raises(ValueError):
        airy.with_target(LDK, "YC-5649SX", 2, 24)
    for temperature in (17, 23.5, 31):
        with pytest.raises(ValueError):
            airy.with_target(LDK, "YC-5649SX", 1, temperature)


def test_cleaning_discovery():
    assert 0xF0 in monitored_epcs_for(0x0130, 0x88)
    args = device("YC-5649SX", LDK, "", writable=False)
    sensor = binary_sensor._cleaning_entity(*args)
    assert sensor.is_on is None
    assert button._cleaning_entity(*args) is None
    for model, manufacturer in [("other", 0x88), ("YC-5649SX", 0)]:
        args = device(model, LDK, "", manufacturer)
        assert binary_sensor._cleaning_entity(*args) is None
        assert button._cleaning_entity(*args) is None


@pytest.mark.parametrize("model", ["YC-5649SX", "YC-4049SX"])
async def test_reset_preserves_live_flags(model):
    coordinator, node = device(model, LDK, "")
    sensor = binary_sensor._cleaning_entity(coordinator, node)
    reset = button._cleaning_entity(coordinator, node)
    node.properties[0xF0] = b"0010"
    assert sensor.is_on is True
    client = coordinator.config_entry.runtime_data.client
    client.get = AsyncMock(
        side_effect=[
            [Property(epc=0xF0, edt=b"1011")],
            [Property(epc=0xF0, edt=b"1001")],
        ]
    )
    reset._send_property = AsyncMock()
    await reset.async_press()
    reset._send_property.assert_awaited_once_with(0xF0, b"1001")
    assert client.get.await_count == 2
    node.properties[0xF0] = b"0000"
    assert sensor.is_on is False


@pytest.mark.parametrize("data", [b"0000", b"00", b"0020", b"00100"])
async def test_reset_avoids_unnecessary_or_invalid_writes(data):
    coordinator, node = device("YC-5649SX", LDK, "")
    reset = button._cleaning_entity(coordinator, node)
    coordinator.config_entry.runtime_data.client.get = AsyncMock(
        return_value=[Property(epc=0xF0, edt=data)]
    )
    reset._send_property = AsyncMock()
    if data == b"0000":
        await reset.async_press()
    else:
        with pytest.raises(HomeAssistantError):
            await reset.async_press()
    reset._send_property.assert_not_awaited()


@pytest.mark.parametrize(
    "model,config,slots", [("YC-5649SX", LDK, [13, 20]), ("YC-4049SX", ROOM, [13])]
)
async def test_keep_temperature_and_timer(model, config, slots):
    live = bytearray(config)
    live[7] = 0x32
    for slot in slots:
        live[slot] = 0x33
    coordinator, node = device(model, bytes(live), "1a 17 17 ff 2b 07 08")
    node.properties[0x80] = b"\x30"
    climates = _climates(coordinator, node)
    sensors = sensor._airy_zones(coordinator, node)
    timers = switch._airy_zones(coordinator, node)
    assert len(sensors) == len(timers) == len(climates) - 1
    zone, state, timer = climates[2], sensors[1], timers[1]
    assert state.native_value == "キープ運転"
    assert zone.native_target_temperature == config[8]
    assert zone.native_current_temperature == 23
    assert timer.is_on is True

    async def read(*args, **kwargs):
        return [Property(epc=0xF1, edt=bytes(live))]

    async def write(epc, data):
        assert epc == 0xF1
        await asyncio.sleep(0)
        live[:] = data
        node.properties[epc] = data

    coordinator.config_entry.runtime_data.client.get = read
    zone._send_property = timer._send_property = write
    expected = bytearray(live)
    expected[8] = 25
    if model == "YC-5649SX":
        expected[15] = 25
    for slot in slots:
        expected[slot] = 0x30
    await asyncio.gather(
        zone.async_set_temperature(temperature=25), timer.async_turn_off()
    )
    assert live == expected
    assert timer.is_on is False
    await timer.async_turn_on()
    for slot in slots:
        expected[slot] = 0x33
    assert live == expected
    assert state.native_value == "キープ運転"
    node.properties[0x80] = b"\x31"
    assert state.native_value == "停止"


def test_timer_validation():
    assert switch._airy_zones(*device("YC-4049SX", ROOM, "", writable=False)) == []
    assert sensor._airy_zones(*device("other", ROOM, "")) == []
    bad = bytearray(ROOM)
    bad[6] = 0xFF
    assert airy.timer(bad, 0) is None
    with pytest.raises(ValueError):
        airy.with_timer(bad, "YC-4049SX", 0, 1)


async def test_room_timer_select():
    frame = bytes.fromhex(
        "31 17 41 30 00 00 31 32 18 41 30 00 00 32 32 1a 41 30 00 00 33 00 00 00 00 00 00 00"
    )
    coordinator, node = device("YC-4049SX", frame, "17 17 1a ff 2b 09 08")
    choices = select._airy_timers(coordinator, node)
    assert [s.current_option for s in choices] == [
        "タイマー1",
        "タイマー2",
        "タイマー3",
    ]
    assert [s.native_value for s in sensor._airy_zones(coordinator, node)] == [
        "通常運転",
        "キープ運転",
        "キープ運転",
    ]
    toggle = switch._airy_zones(coordinator, node)[1]

    async def read(*args, **kwargs):
        return [Property(epc=0xF1, edt=node.properties[0xF1])]

    async def write(epc, data):
        node.properties[epc] = data

    coordinator.config_entry.runtime_data.client.get = read
    choices[1]._send_property = toggle._send_property = write
    await choices[1].async_select_option("無効")
    assert toggle.is_on is False
    await toggle.async_turn_on()
    assert node.properties[0xF1] == frame
    await choices[1].async_select_option("タイマー3")
    assert node.properties[0xF1] == frame[:13] + b"\x33" + frame[14:]
    assert toggle.is_on is True
    assert choices[1].current_option == "タイマー3"


async def test_monitor_keeps_baseline_on_timeout_and_empty_data():
    coordinator, node = device("YC-5649SX", LDK, "", writable=False)
    coordinator.airy_history = {node.device_key: []}
    monitor = switch._airy_monitor(coordinator, node)
    runtime = coordinator.config_entry.runtime_data
    runtime.diagnostics_lock = asyncio.Lock()
    before = [Property(epc=0xF1, edt=LDK)]
    after = [Property(epc=0xF1, edt=b"2" + LDK[1:])]
    runtime.client.get = AsyncMock(
        side_effect=[
            before,
            [],
            TimeoutError(),
            [],
            [Property(epc=0xF1, edt=b"")],
            [],
            after,
            [],
            after,
            [],
        ]
    )
    for _ in range(3):
        await monitor._sample()
    assert coordinator.airy_history[node.device_key] == []
    await monitor._sample()
    await monitor._sample()
    (line,) = coordinator.airy_history[node.device_key]
    assert line.endswith("YC-5649SX F1[0] 31 → 32 系統A キープ運転")
    assert runtime.client.get.await_args_list[0].args[2] == [0xF0, 0xF1]
    assert runtime.client.get.await_args_list[1].args[2] == [0xFA]
    runtime.client.set.assert_not_called()
    assert switch._airy_monitor(*device("other", ROOM, "")) is None


async def test_monitor_lifecycle():
    coordinator, node = device("YC-4049SX", ROOM, "")
    coordinator.airy_history = {}
    monitor = switch._airy_monitor(coordinator, node)
    monitor.async_write_ha_state = Mock()
    monitor._sample = AsyncMock()
    entry = coordinator.config_entry
    entry.async_create_background_task.side_effect = lambda hass, coro, name: (
        asyncio.create_task(coro, name=name)
    )
    assert not monitor.is_on
    await monitor.async_turn_on()
    await monitor.async_turn_on()
    await asyncio.sleep(0)
    task = monitor._task
    assert monitor.is_on
    monitor._sample.assert_awaited_once()
    await monitor.async_turn_off()
    assert not monitor.is_on
    assert task.cancelled()
    entry.async_create_background_task.assert_called_once()


def test_airy_read_only_sensors():
    assert airy.SCHEDULE_EPCS <= monitored_epcs_for(0x0130, 0x88)
    coordinator, node = device(
        "YC-4049SX", ROOM, "17 15 1a ff 2d 07 08", writable=False, schedules=True
    )
    *zones, humidity, a, b, c, schedule = sensor._airy_sensors(coordinator, node)
    assert len(zones) == 3
    assert all(zone.native_value == "無効" for zone in (a, b, c))
    assert humidity.native_value == 45
    assert humidity.native_unit_of_measurement == "%"
    assert schedule.native_value is None
    node.properties[0xF4] = bytes.fromhex("00 c0 0f c0 ff 3f") + bytes(66)
    node.properties[0xF5] = bytes(71)
    assert schedule.native_value == "F4"
    assert schedule.extra_state_attributes["f4"][0][0] == "07:00-10:00、15:00-23:00"
    node.properties[0xF5] = bytes(66) + bytes.fromhex("01 00 00 00 00 80")
    assert schedule.native_value == "F4 / F5"
    assert schedule.extra_state_attributes["f5"][3][2] == "00:00-00:30、23:30-24:00"
    assert sensor._airy_sensors(*device("other", ROOM, "", schedules=True)) == []


def test_timer_morning_edits():
    for value, start in [(0xFC, "05:00"), (0xF0, "06:00"), (0xC0, "07:00")]:
        groups = airy.schedules(bytes([0, value, 15]) + bytes(69))
        assert groups[0] == [f"{start}-10:00", "終日キープ", "終日キープ"]
    assert airy.schedules(bytes([255]) * 72)[0][0] == "00:00-24:00"
    assert airy.schedules(bytes(73)) == []


def test_estimated_humidity():
    assert airy.estimated_humidity(bytes(6)) is None
    for value in [0, 44, 100, 101, 255]:
        data = bytes(4) + bytes([value, 7, 8])
        assert airy.estimated_humidity(data) == (value if value <= 100 else None)


def test_zone_timer_text():
    frame = bytearray(ROOM)
    frame[6:21:7] = bytes.fromhex("31 32 33")
    coordinator, node = device("YC-4049SX", bytes(frame), "", schedules=True)
    *_, a, b, c, summary = sensor._airy_sensors(coordinator, node)
    assert a.native_value is None
    f4 = bytearray(72)
    f4[:6] = bytes.fromhex("00 c0 0f 00 ff 3f")
    f4[42:48] = bytes.fromhex("00 00 00 00 c0 3f")
    node.properties[0xF4] = bytes(f4)
    node.properties[0xF5] = bytes(12) + bytes.fromhex("00 c0 7f 00 ff ff") + bytes(54)
    assert [s.native_value for s in (a, b, c)] == [
        "700-1000, 1600-2300",
        "1900-2300",
        "700-1130, 1600-2400",
    ]
    assert len({s.unique_id for s in (a, b, c, summary)}) == 4
    node.properties[0xF1] = airy.with_timer(bytes(frame), "YC-4049SX", 0, 2)
    assert a.native_value == "終日キープ"
    node.properties[0xF1] = ROOM
    assert a.native_value == "無効"
    node.properties[0xF1] = b""
    assert a.native_value is None
    assert airy.selected_hours(bytes(71), 1, 1) is None
    assert airy.selected_hours(bytes([255]) * 72, 1, 1) == "000-2400"
    assert len(airy.selected_hours(bytes([0x55]) * 72, 1, 1)) <= 255
