"""Diagnostics must never carry the device key or the API token."""

import json

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant

from custom_components.tinxylocal.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .const import API_KEY, CHIP_ID, MQTT_PASS


async def test_diagnostics_redacts_secrets(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    """The key appears in entry data, the cloud record and the node: all redacted."""
    diag = await async_get_config_entry_diagnostics(hass, loaded_entry)
    dumped = json.dumps(diag)

    assert MQTT_PASS not in dumped
    assert API_KEY not in dumped
    assert diag["entry"]["unique_id"] == CHIP_ID
    assert diag["last_update_success"] is True
    assert diag["data"]  # the last /info is there to debug from
