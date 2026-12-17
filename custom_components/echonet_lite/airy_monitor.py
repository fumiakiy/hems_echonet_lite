"""Opt-in, read-only Kaiteki Airy property tracing."""

import asyncio
import logging
from collections import deque
from contextlib import suppress
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.util import dt as dt_util
from pyhems import NodeState

from . import kaiteki_airy as airy
from .coordinator import EchonetLiteCoordinator
from .entity import EchonetLiteEntity

_LOGGER = logging.getLogger(__name__)
INTERVAL = 30
HISTORY_SIZE = 1000


def _label(model: str, epc: int, index: int, value: int) -> str:
    """Annotate observed fields without inferring occupancy."""
    if epc == airy.INDICATORS and index == 2:
        return "お掃除"
    if epc == airy.TEMPERATURES:
        if index == 4:
            return "推定湿度"
        if index == 5:
            return "外気温"
        if index >= 3:
            return "未解析"
        slot, field = index, "室温"
    elif epc == airy.ZONE_CONFIG:
        slot, offset = divmod(index, airy.SLOT_SIZE)
        field = {
            0: airy.OPERATION.get(value, "運転状態"),
            1: "設定温度",
            2: "風量",
            6: "おすすめタイマー",
        }.get(offset, "未解析")
    else:
        return "未解析"
    zones = airy.ZONES[model]
    if slot < len(zones):
        return f"系統{zones[slot]} {field}"
    return f"第{slot + 1}枠 {field}"


def changes(model: str, epc: int, before: bytes, after: bytes) -> list[str]:
    """Compare successive non-empty responses, with zero-based offsets."""
    result = []
    if len(before) != len(after):
        result.append(f"{epc:02X} 長さ {len(before)} → {len(after)}")
    for index, (old, new) in enumerate(zip(before, after, strict=False)):
        if old != new:
            result.append(
                f"{epc:02X}[{index}] {old:02X} → {new:02X} {_label(model, epc, index, new)}"
            )
    return result


class KaitekiAiryMonitor(EchonetLiteEntity, SwitchEntity):
    """A local switch, independent of the air conditioner's power state."""

    _attr_name = "独自プロパティ差分記録"
    _attr_icon = "mdi:clipboard-text-clock-outline"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_is_on = False

    def __init__(self, coordinator: EchonetLiteCoordinator, node: NodeState) -> None:
        super().__init__(coordinator, node)
        self._attr_unique_id = f"{node.device_key}-kaiteki-airy-monitor"
        self._task: asyncio.Task[None] | None = None
        self._previous: dict[int, bytes] = {}
        self._failed: set[int] = set()

    @property
    def available(self) -> bool:
        # Allow disabling the local sampler while the appliance is offline.
        return True

    async def async_turn_on(self, **kwargs: Any) -> None:
        if self._task is not None and not self._task.done():
            return
        self._previous.clear()
        self._failed.clear()
        self.coordinator.airy_history[self._node.device_key] = deque(
            maxlen=HISTORY_SIZE
        )
        self._task = self.coordinator.config_entry.async_create_background_task(
            self.hass, self._run(), name=f"airy_monitor_{self._node.product_code}"
        )
        self._attr_is_on = True
        self.async_write_ha_state()

    async def _stop(self) -> None:
        task, self._task = self._task, None
        self._attr_is_on = False
        if task is not None and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._stop()
        self.async_write_ha_state()

    async def async_will_remove_from_hass(self) -> None:
        await self._stop()
        await super().async_will_remove_from_hass()

    async def _run(self) -> None:
        while True:
            await self._sample()
            await asyncio.sleep(INTERVAL)

    async def _sample(self) -> None:
        node = self._node
        runtime = self.coordinator.config_entry.runtime_data
        # Split at FA to keep each response below a typical UDP MTU.
        for start, end in ((0xF0, 0xFA), (0xFA, 0xFF)):
            epcs = [epc for epc in range(start, end) if epc in node.get_epcs]
            if not epcs:
                continue
            try:
                async with runtime.diagnostics_lock:
                    props = await runtime.client.get(
                        node.node_id, node.eoj, epcs, request_timeout=5
                    )
            except Exception as err:
                # Log once per outage. Do not discard good data on a timeout.
                if start not in self._failed:
                    self._failed.add(start)
                    _LOGGER.warning(
                        "Kaiteki Airy %s %02X read failed: %s",
                        node.product_code,
                        start,
                        type(err).__name__,
                    )
                continue
            self._failed.discard(start)
            for prop in props:
                if prop.epc not in epcs or not prop.edt:
                    continue
                value = bytes(prop.edt)
                before = self._previous.get(prop.epc)
                self._previous[prop.epc] = value
                if before is None or before == value:
                    continue
                stamp = dt_util.now().isoformat(timespec="seconds")
                for change in changes(node.product_code or "", prop.epc, before, value):
                    line = f"{stamp} {node.product_code} {change}"
                    self.coordinator.airy_history[node.device_key].append(line)
                    _LOGGER.info("Kaiteki Airy %s", line)
