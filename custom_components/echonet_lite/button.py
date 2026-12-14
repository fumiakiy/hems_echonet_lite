"""Button platform for the HEMS Echonet Lite integration."""

import asyncio
from dataclasses import dataclass
from typing import override

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from pyhems import EntityDefinition, NodeState

from . import kaiteki_airy as airy
from .coordinator import EchonetLiteCoordinator
from .entity import (
    EchonetLiteDescribedEntity,
    EchonetLiteEntity,
    EchonetLiteEntityDescription,
    build_platform_descriptions,
    setup_common_platform,
)
from .prop import EnumProp
from .runtime import EchonetLiteConfigEntry

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class EchonetLiteButtonEntityDescription(
    ButtonEntityDescription, EchonetLiteEntityDescription
):
    """Entity description that also stores EPC metadata."""

    prop: EnumProp
    press_value: str

    @classmethod
    @override
    def build_from_entity_def(
        cls,
        class_code: int,
        entity_def: EntityDefinition,
    ) -> EchonetLiteButtonEntityDescription:
        """Construct a button description from an EntityDefinition.

        Raises:
            ValueError: If entity has no enum values (unsupported for button)
        """
        if not entity_def.enum_values:
            raise ValueError(
                f"Button entity requires enum values, but {entity_def.id} has none"
            )
        prop = EnumProp.from_entity_def(entity_def)
        return cls(
            key=f"{entity_def.epc:02x}",
            prop=prop,
            # Use the converted key so it matches the codec of ``prop``.
            press_value=prop.options[0],
            **cls._common_kwargs(entity_def),
        )


_DESCRIPTIONS: dict[int, list[EchonetLiteButtonEntityDescription]] = (
    build_platform_descriptions(Platform.BUTTON, EchonetLiteButtonEntityDescription)
)


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: EchonetLiteConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up ECHONET Lite buttons from a config entry."""
    setup_common_platform(
        entry,
        async_add_entities,
        Platform.BUTTON.value,
        _DESCRIPTIONS,
        EchonetLiteButton,
        extra_entity=_cleaning_entity,
    )


class EchonetLiteButton(
    EchonetLiteDescribedEntity[EchonetLiteButtonEntityDescription], ButtonEntity
):
    """Representation of a write-only ECHONET Lite property as a button.

    Button entities are used for write-only properties that represent one-shot
    commands (e.g., reset operations). The button press sends a predefined EDT
    value via ECHONET Lite SetC command.
    """

    @override
    async def async_press(self) -> None:
        """Send the button press command via the pyhems runtime client."""
        await self._send_prop(self.description.prop, self.description.press_value)


def _cleaning_entity(
    coordinator: EchonetLiteCoordinator, node: NodeState
) -> KaitekiAiryReset | None:
    if airy.supports_cleaning(node) and airy.INDICATORS in node.set_epcs:
        return KaitekiAiryReset(coordinator, node)
    return None


class KaitekiAiryReset(EchonetLiteEntity, ButtonEntity):
    """Clear only the cleaning reminder after maintenance."""

    _attr_name = "お掃除インジケータをリセット"
    _attr_icon = "mdi:notification-clear-all"

    def __init__(self, coordinator: EchonetLiteCoordinator, node: NodeState) -> None:
        super().__init__(coordinator, node)
        self._attr_unique_id = f"{node.device_key}-kaiteki-airy-cleaning-reset"
        self._subscribed_epcs = frozenset({airy.INDICATORS})
        self._lock = asyncio.Lock()

    async def _read_indicators(self) -> bytes:
        node = self._node
        client = self.coordinator.config_entry.runtime_data.client
        try:
            props = await client.get(
                node.node_id, node.eoj, [airy.INDICATORS], request_timeout=5
            )
        except TimeoutError as err:
            raise HomeAssistantError(
                "お掃除インジケータの読み取りがタイムアウトしました"
            ) from err
        data = next((p.edt for p in props if p.epc == airy.INDICATORS), b"")
        if airy.cleaning_required(data) is None:
            raise HomeAssistantError("お掃除インジケータの値を確認できませんでした")
        return data

    async def async_press(self) -> None:
        async with self._lock:
            data = await self._read_indicators()
            if not airy.cleaning_required(data):
                return
            await self._send_property(airy.INDICATORS, data[:2] + b"\x30" + data[3:])
            if airy.cleaning_required(await self._read_indicators()):
                await asyncio.sleep(1)
                if airy.cleaning_required(await self._read_indicators()):
                    raise HomeAssistantError("リセット後もお掃除インジケータがONです")
