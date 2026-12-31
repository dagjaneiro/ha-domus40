"""Config flow for EFAPEL Domus40."""

from __future__ import annotations

import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import (
    Domus40AuthError,
    Domus40Client,
    Domus40ConnectionError,
    Domus40Error,
    sanitize_host,
)
from .const import (
    CONF_INVERT_DIRECTION,
    CONF_SCAN_INTERVAL,
    DEFAULT_INVERT_DIRECTION,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


def _build_user_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, "")): str,
            vol.Required(
                CONF_PORT, default=defaults.get(CONF_PORT, DEFAULT_PORT)
            ): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
            vol.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME, "")): str,
            vol.Required(CONF_PASSWORD, default=defaults.get(CONF_PASSWORD, "")): str,
        }
    )


async def _validate_connection(
    hass: Any,
    host: str,
    port: int,
    username: str,
    password: str,
) -> None:
    """Validate credentials by authenticating and fetching devices."""
    session = async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar())
    client = Domus40Client(
        session=session,
        host=host,
        port=port,
        username=username,
        password=password,
    )
    await client.async_fetch_snapshot()


class Domus40ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for EFAPEL Domus40."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            host = sanitize_host(user_input[CONF_HOST])
            port = int(user_input[CONF_PORT])
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]

            await self.async_set_unique_id(f"{host}:{port}")
            self._abort_if_unique_id_configured()

            try:
                await _validate_connection(self.hass, host, port, username, password)
            except Domus40AuthError:
                errors["base"] = "invalid_auth"
            except Domus40ConnectionError:
                errors["base"] = "cannot_connect"
            except Domus40Error:
                _LOGGER.exception("Domus40 API error during setup")
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected error during Domus40 setup")
                errors["base"] = "unknown"
            else:
                return self.async_create_entry(
                    title=f"Domus40 ({host})",
                    data={
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=_build_user_schema(user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle reconfiguration of host, port, or credentials."""
        reconfigure_entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            host = sanitize_host(user_input[CONF_HOST])
            port = int(user_input[CONF_PORT])
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]

            try:
                await _validate_connection(self.hass, host, port, username, password)
            except Domus40AuthError:
                errors["base"] = "invalid_auth"
            except Domus40ConnectionError:
                errors["base"] = "cannot_connect"
            except Domus40Error:
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected error during Domus40 reconfigure")
                errors["base"] = "unknown"
            else:
                return self.async_update_reload_and_abort(
                    reconfigure_entry,
                    title=f"Domus40 ({host})",
                    data_updates={
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                    },
                )

        defaults = user_input or {
            CONF_HOST: reconfigure_entry.data.get(CONF_HOST, ""),
            CONF_PORT: reconfigure_entry.data.get(CONF_PORT, DEFAULT_PORT),
            CONF_USERNAME: reconfigure_entry.data.get(CONF_USERNAME, ""),
            CONF_PASSWORD: "",
        }
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_build_user_schema(defaults),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> ConfigFlowResult:
        """Handle re-authentication when credentials expire or change."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Prompt user for updated credentials."""
        reauth_entry = self._get_reauth_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            host = sanitize_host(reauth_entry.data[CONF_HOST])
            port = int(reauth_entry.data.get(CONF_PORT, DEFAULT_PORT))
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]

            try:
                await _validate_connection(self.hass, host, port, username, password)
            except Domus40AuthError:
                errors["base"] = "invalid_auth"
            except Domus40ConnectionError:
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected error during Domus40 reauth")
                errors["base"] = "unknown"
            else:
                return self.async_update_reload_and_abort(
                    reauth_entry,
                    data_updates={
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                    },
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_USERNAME,
                        default=reauth_entry.data.get(CONF_USERNAME, ""),
                    ): str,
                    vol.Required(CONF_PASSWORD): str,
                }
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow handler."""
        return Domus40OptionsFlow()


class Domus40OptionsFlow(OptionsFlow):
    """Handle Domus40 options (direction inversion & poll interval)."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_INVERT_DIRECTION,
                        default=self.config_entry.options.get(
                            CONF_INVERT_DIRECTION, DEFAULT_INVERT_DIRECTION
                        ),
                    ): bool,
                    vol.Required(
                        CONF_SCAN_INTERVAL,
                        default=self.config_entry.options.get(
                            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
                        ),
                    ): vol.All(vol.Coerce(int), vol.Range(min=5, max=300)),
                }
            ),
        )
