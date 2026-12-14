"""Shared read-modify-write for Kaiteki Airy climate and timer entities."""

from collections.abc import Callable

from homeassistant.exceptions import HomeAssistantError
from pyhems import NodeState

from . import kaiteki_airy as airy
from .coordinator import EchonetLiteCoordinator
from .entity import EchonetLiteEntity


class AiryZoneEntity(EchonetLiteEntity):
    """A zone in a unit-wide 0xF1 configuration."""

    def __init__(
        self,
        coordinator: EchonetLiteCoordinator,
        node: NodeState,
        index: int,
        label: str,
    ) -> None:
        super().__init__(coordinator, node)
        self._index = index
        self._attr_name = f"Zone {label}"
        self._attr_unique_id = f"{node.device_key}-kaiteki-airy-{label.lower()}"
        self._subscribed_epcs = frozenset({airy.ZONE_CONFIG})

    async def _edit_config(self, edit: Callable[[bytes], bytes]) -> None:
        node = self._node
        client = self.coordinator.config_entry.runtime_data.client
        async with self.coordinator.property_locks[node.device_key, airy.ZONE_CONFIG]:
            try:
                properties = await client.get(
                    node.node_id, node.eoj, [airy.ZONE_CONFIG], request_timeout=5
                )
            except TimeoutError as err:
                raise HomeAssistantError("Kaiteki Airy zone read timed out") from err
            config = next((p.edt for p in properties if p.epc == airy.ZONE_CONFIG), b"")
            try:
                updated = edit(config)
            except ValueError as err:
                raise HomeAssistantError(str(err)) from err
            if updated != config:
                await self._send_property(airy.ZONE_CONFIG, updated)

    @property
    def _timer_number(self) -> int | None:
        return airy.timer(self._node.properties.get(airy.ZONE_CONFIG, b""), self._index)

    async def _set_timer(self, number: int | None) -> None:
        """Select 0-3, or resume the previous timer on switch-on."""

        def edit(data: bytes) -> bytes:
            key = (self._node.device_key, self._index)
            previous = self.coordinator.last_airy_timers
            current = airy.timer(data, self._index)
            selected = (
                number if number is not None else (current or previous.get(key, 1))
            )
            updated = airy.with_timer(
                data, self._node.product_code or "", self._index, selected
            )
            if current and selected == 0:
                previous[key] = current
            return updated

        await self._edit_config(edit)
