"""WristHub: per-child limits for Apple Watch, enforced by this server."""

import logging
from pathlib import Path

from aiohttp import web

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
)

from homeassistant.helpers.start import async_at_started

from .api import VIEWS
from .const import CONF_PORT, DOMAIN, VERSION
from .manager import Manager
from .pairing import Pairing
from .tls import prepare, supported

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Load children and open the API."""
    if not supported():
        raise ConfigEntryError("Post-quantum encryption needs OpenSSL 3.5 or later. Update Home Assistant.")
    manager = Manager(hass)
    await manager.load()
    context, fingerprint = await hass.async_add_executor_job(
        prepare, Path(hass.config.path(".storage", "wristhub_tls.pem"))
    )
    manager.pairing = Pairing(fingerprint)
    hass.data[DOMAIN] = manager
    if not hass.data.get(f"{DOMAIN}_views"):
        for view in VIEWS:
            hass.http.register_view(view)
        await hass.http.async_register_static_paths([
            StaticPathConfig("/wristhub_static", str(Path(__file__).parent / "frontend"), False)
        ])
        hass.data[f"{DOMAIN}_views"] = True

    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=DOMAIN,
        webcomponent_name="wristhub-panel",
        sidebar_title="WristHub",
        sidebar_icon="mdi:watch-variant",
        module_url=f"/wristhub_static/panel.js?v={VERSION}",
        require_admin=True,
    )
    entry.async_on_unload(lambda: frontend.async_remove_panel(hass, DOMAIN))

    @callback
    def moved(_event) -> None:
        # A device changed rooms, so what a child may use may have changed too.
        manager.notify()

    # A second, encrypted door to the same web server. Logins, permissions and IP
    # bans work as usual, and nothing travels unencrypted, not even inside the machine.
    port = entry.data[CONF_PORT]

    async def open_door(_hass: HomeAssistant) -> None:
        site = web.TCPSite(hass.http.runner, port=port, ssl_context=context)
        await site.start()
        entry.async_on_unload(site.stop)

    async def open_late(_hass: HomeAssistant) -> None:
        try:
            await open_door(_hass)
        except OSError as err:
            _LOGGER.error("Watches can't connect: port %s is in use (%s)", port, err)

    if hass.http.runner is None:
        # Home Assistant is still starting and its web server isn't up yet.
        entry.async_on_unload(async_at_started(hass, open_late))
    else:
        try:
            await open_door(hass)
        except OSError as err:
            hass.data.pop(DOMAIN)
            raise ConfigEntryNotReady(f"Port {port} is in use") from err

    for event in (ar.EVENT_AREA_REGISTRY_UPDATED, dr.EVENT_DEVICE_REGISTRY_UPDATED, er.EVENT_ENTITY_REGISTRY_UPDATED):
        entry.async_on_unload(hass.bus.async_listen(event, moved))

    async def begin(_hass: HomeAssistant) -> None:
        manager.alerts.start()

    # Not before everything has loaded, or a restart would look like doors opening.
    entry.async_on_unload(async_at_started(hass, begin))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Close the API and end every watch's live connection."""
    manager = hass.data.pop(DOMAIN)
    manager.live.close()
    manager.alerts.close()
    manager.announcer.close()
    manager.notify()
    return True
