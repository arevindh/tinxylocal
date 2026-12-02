"""Config flow tests. Bronze `config-flow-test-coverage` wants all paths."""

from ipaddress import ip_address
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from homeassistant import config_entries
from homeassistant.const import CONF_API_KEY, CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from custom_components.tinxylocal.const import (
    CONF_DEVICE_ID,
    CONF_POLLING_INTERVAL,
    CONF_RATE_LIMIT_DELAY,
    CONF_REQUEST_TIMEOUT,
    DOMAIN,
)

from .const import (
    API_KEY,
    CHIP_ID,
    CLOUD_DEVICES,
    CLOUD_DEVICES_WITH_HUB_BULB,
    CLOUD_HUB_BULB,
    CLOUD_URL,
    DEVICE_ID,
    DEVICE_INFO,
    FAN_INFO,
    ENTRY_DATA,
    HOST,
    INFO_URL,
    MQTT_PASS,
)

DISCOVERY = ZeroconfServiceInfo(
    ip_address=ip_address(HOST),
    ip_addresses=[ip_address(HOST)],
    hostname="tinxy3de52.local.",
    name="tinxy3de52._http._tcp.local.",
    port=80,
    type="_http._tcp.local.",
    properties={},
)


async def _start_cloud(hass: HomeAssistant):
    """Open the user flow and pick the cloud path from the menu."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.MENU
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "cloud"}
    )


# --------------------------------------------------------------- cloud flow


async def test_user_flow_creates_entry(
    hass: HomeAssistant, device_online: AiohttpClientMocker
) -> None:
    """Token, then device plus IP, produces an entry keyed on the chip id."""
    result = await _start_cloud(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "cloud"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY}
    )
    assert result["step_id"] == "select_device"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_DEVICE_ID: DEVICE_ID, CONF_HOST: HOST}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Hall"
    assert result["data"][CONF_HOST] == HOST
    assert result["data"]["mqtt_pass"] == MQTT_PASS
    # unique_id is the chip id, so discovery recognises this device later
    assert result["result"].unique_id == CHIP_ID


async def test_user_flow_unknown_error(hass: HomeAssistant) -> None:
    """An unexpected failure while validating shows an error, not a crash."""
    with patch(
        "custom_components.tinxylocal.config_flow.validate_input",
        side_effect=RuntimeError("boom"),
    ):
        result = await _start_cloud(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_API_KEY: API_KEY}
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "unknown"}


async def test_user_flow_invalid_auth(hass: HomeAssistant) -> None:
    """A rejected token is reported as invalid auth."""
    from custom_components.tinxylocal.config_flow import InvalidAuth

    with patch(
        "custom_components.tinxylocal.config_flow.validate_input",
        side_effect=InvalidAuth,
    ):
        result = await _start_cloud(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_API_KEY: API_KEY}
        )
    assert result["errors"] == {"base": "invalid_auth"}


async def test_user_flow_cannot_connect(hass: HomeAssistant) -> None:
    """A cloud outage is reported as cannot connect."""
    from custom_components.tinxylocal.config_flow import CannotConnect

    with patch(
        "custom_components.tinxylocal.config_flow.validate_input",
        side_effect=CannotConnect,
    ):
        result = await _start_cloud(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_API_KEY: API_KEY}
        )
    assert result["errors"] == {"base": "cannot_connect"}


@pytest.mark.parametrize(
    ("status", "error"),
    [
        ("wrong_chip_id", "wrong_chip_id"),
        ("api_not_available", "api_not_available"),
        ("connection_error", "cannot_connect"),
    ],
)
async def test_select_device_rejects_bad_ip(
    hass: HomeAssistant, device_online: AiohttpClientMocker, status: str, error: str
) -> None:
    """A wrong or unreachable IP must not silently attach to another device."""
    result = await _start_cloud(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY}
    )
    with patch(
        "custom_components.tinxylocal.hub.TinxyLocalHub.validate_ip",
        return_value=status,
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_DEVICE_ID: DEVICE_ID, CONF_HOST: HOST}
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}


async def test_select_device_unknown_device(
    hass: HomeAssistant, device_online: AiohttpClientMocker
) -> None:
    """An id absent from the account is rejected.

    The step is driven directly because the form schema is `vol.In(...)`, which
    rejects an unknown id before the step body runs. The guard inside the step
    is the defence for a stale cached device list.
    """
    from custom_components.tinxylocal.config_flow import ConfigFlow

    flow = ConfigFlow()
    flow.hass = hass
    flow.handler = DOMAIN
    flow.context = {"source": config_entries.SOURCE_USER}
    flow.api_token = API_KEY

    result = await flow.async_step_select_device(
        {CONF_DEVICE_ID: "does-not-exist", CONF_HOST: HOST}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "device_not_in_account"}


async def test_select_device_hides_configured_devices(
    hass: HomeAssistant, device_online: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    """A device already added is not offered again in the picker."""
    mock_entry.add_to_hass(hass)
    result = await _start_cloud(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"token_choice": "existing"}
    )
    assert result["step_id"] == "select_device"
    options = result["data_schema"].schema[CONF_DEVICE_ID].container
    assert DEVICE_ID not in options
    assert options  # the account's other devices are still there


async def test_existing_token_is_offered(
    hass: HomeAssistant, device_online: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    """With a device already set up, the flow offers the saved token."""
    mock_entry.add_to_hass(hass)
    result = await _start_cloud(hass)
    assert result["step_id"] == "choose_token"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"token_choice": "new"}
    )
    assert result["step_id"] == "cloud"


async def _discover(hass: HomeAssistant, method: str = "zeroconf_confirm"):
    """Announce the device over mDNS and pick a path from the discovery menu."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=DISCOVERY
    )
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "zeroconf_method"
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": method}
    )


# ------------------------------------------------------------ zeroconf flow


async def test_zeroconf_discovery_creates_entry(
    hass: HomeAssistant, device_online: AiohttpClientMocker
) -> None:
    """A discovered device is matched to the account by chip id."""
    result = await _discover(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "zeroconf_confirm"
    assert result["description_placeholders"]["host"] == HOST
    assert result["description_placeholders"]["chip_id"] == CHIP_ID

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Hall"
    assert result["result"].unique_id == CHIP_ID


async def test_zeroconf_skips_hub_bulbs(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A bulb behind the hub has `uuidRef: null` and must not break the lookup."""
    aioclient_mock.get(INFO_URL, json=DEVICE_INFO)
    aioclient_mock.get(CLOUD_URL, json=CLOUD_DEVICES_WITH_HUB_BULB)
    result = await _discover(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == CHIP_ID


async def test_user_flow_skips_hub_bulbs(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The device picker leaves out chip-id-less devices instead of raising."""
    aioclient_mock.get(INFO_URL, json=DEVICE_INFO)
    aioclient_mock.get(CLOUD_URL, json=CLOUD_DEVICES_WITH_HUB_BULB)
    result = await _start_cloud(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY}
    )
    assert result["step_id"] == "select_device"
    offered = result["data_schema"].schema[CONF_DEVICE_ID].container
    assert CLOUD_HUB_BULB["_id"] not in offered
    assert DEVICE_ID in offered


async def test_zeroconf_unreachable_aborts(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A device that does not answer /info is not offered."""
    aioclient_mock.get(INFO_URL, status=500)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=DISCOVERY
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_connect"


async def test_zeroconf_without_chip_id_aborts(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Something answering /info without a chip id is not a usable Tinxy."""
    aioclient_mock.get(INFO_URL, json={"model": "something else"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=DISCOVERY
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "api_not_available"


async def test_zeroconf_existing_device_updates_host(
    hass: HomeAssistant, device_online: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    """DHCP moved the device: adopt the new address, do not duplicate it."""
    mock_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_entry, data={**ENTRY_DATA, CONF_HOST: "10.0.28.99"}
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=DISCOVERY
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert mock_entry.data[CONF_HOST] == HOST


async def test_zeroconf_device_not_in_account(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A Tinxy belonging to a different account is reported clearly."""
    aioclient_mock.get(INFO_URL, json={**DEVICE_INFO, "chip_id": "99999999"})
    aioclient_mock.get(CLOUD_URL, json=CLOUD_DEVICES)
    result = await _discover(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "device_not_in_account"}


REJECTED_TOKEN = {
    "error": "invalid_token",
    "error_description": "Invalid token: access token is invalid",
}


async def test_zeroconf_rejected_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The cloud's 401 for a bad token reads as invalid auth, not a crash."""
    aioclient_mock.get(INFO_URL, json=DEVICE_INFO)
    aioclient_mock.get(CLOUD_URL, status=401, json=REJECTED_TOKEN)
    result = await _discover(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: "bad"}
    )
    assert result["errors"] == {"base": "invalid_auth"}


async def test_zeroconf_cloud_failure(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A cloud lookup failure during discovery is reported, not raised."""
    aioclient_mock.get(INFO_URL, json=DEVICE_INFO)
    result = await _discover(hass)
    with patch(
        "custom_components.tinxylocal.config_flow.read_devices",
        side_effect=RuntimeError("cloud down"),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_API_KEY: API_KEY}
        )
    assert result["errors"] == {"base": "cannot_connect"}


# ----------------------------------------------------------- options flow


async def test_options_flow_saves_settings(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    """Timeout, polling and command spacing round-trip into options."""
    result = await hass.config_entries.options.async_init(loaded_entry.entry_id)
    assert result["step_id"] == "init"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_REQUEST_TIMEOUT: 8,
            CONF_POLLING_INTERVAL: 15,
            CONF_RATE_LIMIT_DELAY: 2,
        },
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert loaded_entry.options[CONF_REQUEST_TIMEOUT] == 8
    assert loaded_entry.options[CONF_POLLING_INTERVAL] == 15
    assert loaded_entry.options[CONF_RATE_LIMIT_DELAY] == 2


async def test_options_flow_rejects_polling_below_timeout(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    """Polling faster than the timeout would overlap requests."""
    result = await hass.config_entries.options.async_init(loaded_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_REQUEST_TIMEOUT: 10,
            CONF_POLLING_INTERVAL: 5,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"polling_interval": "polling_less_than_timeout"}


# ------------------------------------------------------------ reconfigure


async def _start_reconfigure(hass: HomeAssistant, entry: MockConfigEntry):
    """Open the reconfigure flow for an entry."""
    return await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": entry.entry_id,
        },
    )


async def test_reconfigure_rejects_bad_new_token(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    """A replacement token is validated before it is stored."""
    from custom_components.tinxylocal.config_flow import InvalidAuth

    result = await _start_reconfigure(hass, loaded_entry)
    assert result["step_id"] == "reconfigure"
    with patch(
        "custom_components.tinxylocal.config_flow.validate_input",
        side_effect=InvalidAuth,
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_HOST: HOST, CONF_API_KEY: "a-different-token"},
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}
    assert loaded_entry.data[CONF_API_KEY] == API_KEY


async def test_reconfigure_rejected_token_from_cloud(
    hass: HomeAssistant, device_online: AiohttpClientMocker, loaded_entry: MockConfigEntry
) -> None:
    """The cloud's real 401 reply is invalid auth (it was "Unexpected error")."""
    device_online.clear_requests()
    device_online.get(INFO_URL, json=DEVICE_INFO)
    device_online.get(CLOUD_URL, status=401, json=REJECTED_TOKEN)
    result = await _start_reconfigure(hass, loaded_entry)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_API_KEY: "bad"}
    )
    assert result["errors"] == {"base": "invalid_auth"}
    assert loaded_entry.data[CONF_API_KEY] == API_KEY


async def test_reconfigure_rejects_another_device(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    """An address holding different hardware must not be adopted silently."""
    result = await _start_reconfigure(hass, loaded_entry)
    with patch(
        "custom_components.tinxylocal.hub.TinxyLocalHub.validate_ip",
        return_value="wrong_chip_id",
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_HOST: "10.0.28.55", CONF_API_KEY: API_KEY},
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "wrong_chip_id"}
    assert loaded_entry.data[CONF_HOST] == HOST


async def test_lock_gets_a_relay_name_backfilled(
    hass: HomeAssistant, device_online: AiohttpClientMocker
) -> None:
    """Locks come back from the cloud with an empty `devices` list."""
    with patch(
        "custom_components.tinxylocal.hub.TinxyLocalHub.validate_ip", return_value="ok"
    ):
        result = await _start_cloud(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_API_KEY: API_KEY}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_DEVICE_ID: "60a1b2c3d4e5f60718293a4b", CONF_HOST: HOST},
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    # backfilled from deviceTypes so the lock platform has something to name
    assert result["data"]["device"]["devices"] == ["Lock"]


async def test_rejected_token_raises_invalid_auth(hass: HomeAssistant) -> None:
    """validate_input turns a falsy authenticate into InvalidAuth."""
    from custom_components.tinxylocal.config_flow import InvalidAuth, validate_input

    with (
        patch(
            "custom_components.tinxylocal.hub.TinxyLocalHub.authenticate",
            return_value=False,
        ),
        pytest.raises(InvalidAuth),
    ):
        await validate_input(hass, {CONF_API_KEY: API_KEY})


async def test_zeroconf_reuses_a_saved_token(
    hass: HomeAssistant, device_online: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    """A saved token still shows the menu (manual stays reachable) and pre-fills cloud."""
    mock_entry.add_to_hass(hass)
    device_online.clear_requests()
    device_online.get(
        "http://10.0.28.17/info", json={**DEVICE_INFO, "chip_id": "5610150"}
    )
    device_online.get(CLOUD_URL, json=CLOUD_DEVICES)

    result = await _discover(hass)
    assert result["step_id"] == "zeroconf_confirm"
    # the saved token is pre-filled, so submitting the form as-is works
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Front Door"


async def test_reconfigure_updates_host(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    """A device moved by hand can be re-pointed without re-adding it."""
    result = await _start_reconfigure(hass, loaded_entry)
    with patch(
        "custom_components.tinxylocal.hub.TinxyLocalHub.validate_ip", return_value="ok"
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_HOST: "10.0.28.55", CONF_API_KEY: API_KEY},
        )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert loaded_entry.data[CONF_HOST] == "10.0.28.55"


@pytest.mark.parametrize(
    ("error", "expected"),
    [("CannotConnect", "cannot_connect"), ("RuntimeError", "unknown")],
)
async def test_reconfigure_token_update_failures(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, error: str, expected: str
) -> None:
    """A new token that cannot be checked leaves the stored one alone."""
    import custom_components.tinxylocal.config_flow as cf

    exc = getattr(cf, error, None) or RuntimeError
    result = await _start_reconfigure(hass, loaded_entry)
    with patch.object(cf, "validate_input", side_effect=exc):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_HOST: HOST, CONF_API_KEY: "replacement-token"},
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": expected}
    assert loaded_entry.data[CONF_API_KEY] == API_KEY


async def test_reconfigure_accepts_a_new_token(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, device_online: AiohttpClientMocker
) -> None:
    """A replacement token that validates is stored."""
    result = await _start_reconfigure(hass, loaded_entry)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_HOST: HOST, CONF_API_KEY: "a-fresh-token"},
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert loaded_entry.data[CONF_API_KEY] == "a-fresh-token"


# ------------------------------------------------------- manual, no cloud


async def _start_manual(hass: HomeAssistant):
    """Open the user flow and pick the cloud-free path from the menu."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "manual"}
    )


async def test_manual_flow_switch_and_fan(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """IP plus device key, no token: relay count comes from /info, fans from the user."""
    aioclient_mock.get(INFO_URL, json=FAN_INFO)

    result = await _start_manual(hass)
    assert result["step_id"] == "manual"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, "mqtt_pass": MQTT_PASS}
    )
    assert result["step_id"] == "manual_device"
    assert result["description_placeholders"] == {
        "model": "WIFI_3SWITCH_1FAN",
        "relays": "4",
    }

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Bedroom", "fan_relays": ["4"]}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Bedroom"
    assert result["result"].unique_id == FAN_INFO["chip_id"]
    assert CONF_API_KEY not in result["data"]
    assert result["data"]["mqtt_pass"] == MQTT_PASS
    assert result["data"]["device"]["typeId"]["features"] == [
        "SWITCH", "SWITCH", "SWITCH", "FAN",
    ]

    # the platforms read the synthesized record exactly like a cloud one
    from homeassistant.helpers import entity_registry as er

    domains = sorted(
        e.domain
        for e in er.async_entries_for_config_entry(
            er.async_get(hass), result["result"].entry_id
        )
        if e.domain in ("switch", "fan", "lock")
    )
    assert domains == ["fan", "switch", "switch", "switch"]


async def test_manual_flow_lock(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Ticking lock produces the record the lock platform claims."""
    aioclient_mock.get(INFO_URL, json={**DEVICE_INFO, "state": "0"})

    result = await _start_manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, "mqtt_pass": MQTT_PASS}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Front Door", "is_lock": True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    device = result["data"]["device"]
    assert device["typeId"]["gtype"] == "action.devices.types.LOCK"
    assert device["devices"] == ["Front Door"]


async def test_manual_flow_unreachable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A dead address is a form error, not an entry."""
    import aiohttp

    aioclient_mock.get(INFO_URL, exc=aiohttp.ClientError)
    result = await _start_manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, "mqtt_pass": MQTT_PASS}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_manual_flow_already_configured(
    hass: HomeAssistant, device_online: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    """A device added through the cloud is not added again by hand."""
    mock_entry.add_to_hass(hass)
    result = await _start_manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, "mqtt_pass": MQTT_PASS}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_manual_flow_while_discovery_is_pending(
    hass: HomeAssistant, device_online: AiohttpClientMocker
) -> None:
    """An open discovery card must not block adding the device by hand."""
    discovered = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=DISCOVERY
    )
    assert discovered["type"] is FlowResultType.MENU

    result = await _start_manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, "mqtt_pass": MQTT_PASS}
    )
    assert result["step_id"] == "manual_device"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Hall"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    # HA drops the discovery card once the device has an entry
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)


# ------------------------------------------------------ optional token


async def test_token_not_stored_when_unticked(
    hass: HomeAssistant, device_online: AiohttpClientMocker
) -> None:
    """Unticking "remember" leaves no API token in the entry."""
    result = await _start_cloud(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_DEVICE_ID: DEVICE_ID, CONF_HOST: HOST, "save_api_key": False},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert CONF_API_KEY not in result["data"]


async def test_zeroconf_token_not_stored_when_unticked(
    hass: HomeAssistant, device_online: AiohttpClientMocker
) -> None:
    """Discovery honours the same opt-out."""
    result = await _discover(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY, "save_api_key": False}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert CONF_API_KEY not in result["data"]


async def test_reconfigure_blank_token_removes_it(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    """Clearing the token in reconfigure forgets it; the device keeps working."""
    result = await _start_reconfigure(hass, loaded_entry)
    with patch(
        "custom_components.tinxylocal.hub.TinxyLocalHub.validate_ip", return_value="ok"
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: HOST}
        )
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert CONF_API_KEY not in loaded_entry.data


async def test_zeroconf_manual_needs_only_the_key(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A discovered device added without the cloud: IP and model come from discovery."""
    aioclient_mock.get(INFO_URL, json=FAN_INFO)

    result = await _discover(hass, "zeroconf_manual")
    assert result["step_id"] == "zeroconf_manual"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"mqtt_pass": MQTT_PASS}
    )
    assert result["step_id"] == "manual_device"
    assert result["description_placeholders"]["relays"] == "4"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Bedroom", "fan_relays": ["4"]}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == HOST
    assert result["data"]["mqtt_pass"] == MQTT_PASS
    assert result["result"].unique_id == FAN_INFO["chip_id"]
    assert CONF_API_KEY not in result["data"]
