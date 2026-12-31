"""Setup, and connecting watches from the Configure button."""

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
)
from yarl import URL

from .const import CONF_PORT, DEFAULT_PORT, DOMAIN
from .manager import Problem
from .tls import supported


class WristHubFlow(ConfigFlow, domain=DOMAIN):
    """One step."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Choose the port."""
        if not supported():
            return self.async_abort(reason="old_openssl")
        if user_input is not None:
            return self.async_create_entry(title="WristHub", data=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(vol.Coerce(int), vol.Range(1024, 65535))}
            ),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Return the Configure screen."""
        return ConnectWatch()


class ConnectWatch(OptionsFlow):
    """Type the code a watch shows. Only administrators can open this."""

    async def async_step_init(self, user_input=None):
        """Approve one watch."""
        manager = self.hass.data.get(DOMAIN)
        if manager is None:
            return self.async_abort(reason="not_running")
        errors = {}
        if user_input is not None:
            kind, _, who = user_input["who"].partition(":")
            try:
                if kind == "child":
                    await manager.pair_child(who, user_input["code"])
                else:
                    await manager.pair_grownup(who, user_input["code"])
            except Problem:
                errors["code"] = "code"
            else:
                return self.async_abort(reason="done")
        people = [
            SelectOptionDict(value=f"user:{u.id}", label=u.name or "No name")
            for u in await self.hass.auth.async_get_users()
            if u.is_active and not u.system_generated
        ]
        children = [
            SelectOptionDict(value=f"child:{i}", label=f"{c['name']} (child, limited)")
            for i, c in manager.children.items()
        ]
        try:
            host = URL(get_url(self.hass, allow_external=False, allow_cloud=False)).host
        except NoURLAvailableError:
            host = "this server's address"
        port = self.config_entry.data[CONF_PORT]
        return self.async_show_form(
            step_id="init",
            errors=errors,
            description_placeholders={"address": host if port == DEFAULT_PORT else f"{host}:{port}"},
            data_schema=vol.Schema({
                vol.Required("code"): str,
                vol.Required("who"): SelectSelector(SelectSelectorConfig(options=children + people)),
            }),
        )
