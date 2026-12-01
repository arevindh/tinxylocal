"""Diagnostics download for a Tinxy Local entry."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant

from .const import CONF_MQTT_PASS
from .coordinator import TinxyConfigEntry

# The device key lives under three names: the entry's own field, the cloud
# record stored in entry.data["device"], and the coordinator node. Redaction
# recurses, so listing the keys covers every nesting.
TO_REDACT = {CONF_API_KEY, CONF_MQTT_PASS, "mqttPassword", "mqtt_password"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: TinxyConfigEntry
) -> dict[str, Any]:
    """Return entry data, settings and what the device last reported."""
    coordinator = entry.runtime_data
    hub = coordinator.hubs[0]
    return async_redact_data(
        {
            "entry": {
                "title": entry.title,
                "unique_id": entry.unique_id,
                "data": dict(entry.data),
                "options": dict(entry.options),
            },
            "hub": {
                "request_timeout": hub.request_timeout,
                "rate_limit_delay": hub.rate_limit_delay,
            },
            "nodes": coordinator.nodes,
            "last_update_success": coordinator.last_update_success,
            "data": coordinator.data,
            "device_metadata": coordinator.device_metadata,
        },
        TO_REDACT,
    )
