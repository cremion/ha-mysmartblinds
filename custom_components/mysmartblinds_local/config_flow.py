"""Setup screens for MySmartBlinds Local."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
    OptionsFlowWithReload,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    FileSelector,
    FileSelectorConfig,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import (
    CONF_BLINDS,
    CONF_ENABLED,
    CONF_POLL_MINUTES,
    DEFAULT_POLL_MINUTES,
    DOMAIN,
    POLL_CHOICES,
)
from .protocol import BackupError, parse_backup

CONF_BACKUP = "backup"
MAX_BACKUP_BYTES = 5 * 1024 * 1024


def _read_backup(hass: HomeAssistant, file_id: str) -> list[dict[str, str]]:
    with process_uploaded_file(hass, file_id) as path:
        if path.stat().st_size > MAX_BACKUP_BYTES:
            raise BackupError("not_a_backup")
        return parse_backup(path.read_bytes())


def _choose_blinds(blinds: list[dict[str, str]]) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=[
                SelectOptionDict(
                    value=blind["id"],
                    label=f"{blind['room']}: {blind['name']}" if blind["room"] else blind["name"],
                )
                for blind in blinds
            ],
            multiple=True,
            mode=SelectSelectorMode.LIST,
        )
    )


class MySmartBlindsFlow(ConfigFlow, domain=DOMAIN):
    """Take the app's backup and ask which blinds to add."""

    VERSION = 1

    def __init__(self) -> None:
        self._blinds: list[dict[str, str]] = []

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Choose the blinds and how often they are read."""
        return MySmartBlindsOptions()

    async def async_step_bluetooth(self, discovery_info: BluetoothServiceInfoBleak) -> ConfigFlowResult:
        """A motor was heard. All motors lead to the same setup, so show it once."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        return await self.async_step_user()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the backup."""
        await self.async_set_unique_id(DOMAIN, raise_on_progress=False)
        self._abort_if_unique_id_configured()
        return await self._ask_backup("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a newer backup."""
        return await self._ask_backup("reconfigure", user_input)

    async def _ask_backup(self, step: str, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"blind": ""}
        if user_input is not None:
            try:
                self._blinds = await self.hass.async_add_executor_job(
                    _read_backup, self.hass, user_input[CONF_BACKUP]
                )
            except BackupError as err:
                errors[CONF_BACKUP] = err.reason
                placeholders["blind"] = err.blind
            except (OSError, ValueError):
                errors[CONF_BACKUP] = "upload_failed"
            else:
                return await self.async_step_blinds()
        return self.async_show_form(
            step_id=step,
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_BACKUP): FileSelector(
                        FileSelectorConfig(accept=".json,application/json")
                    )
                }
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_blinds(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask which blinds to add."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if enabled := user_input[CONF_ENABLED]:
                data = {CONF_BLINDS: self._blinds}
                if self.source == "reconfigure":
                    entry = self._get_reconfigure_entry()
                    return self.async_update_reload_and_abort(
                        entry, data=data, options={**entry.options, CONF_ENABLED: enabled}
                    )
                return self.async_create_entry(
                    title="MySmartBlinds",
                    data=data,
                    options={CONF_ENABLED: enabled, CONF_POLL_MINUTES: DEFAULT_POLL_MINUTES},
                )
            errors[CONF_ENABLED] = "choose_one"
        ids = [blind["id"] for blind in self._blinds]
        if self.source == "reconfigure":
            before = self._get_reconfigure_entry()
            known = {blind["id"] for blind in before.data[CONF_BLINDS]}
            # Blinds left out before stay out. New ones come in.
            ids = [i for i in ids if i in before.options[CONF_ENABLED] or i not in known]
        return self.async_show_form(
            step_id="blinds",
            data_schema=vol.Schema(
                {vol.Required(CONF_ENABLED, default=ids): _choose_blinds(self._blinds)}
            ),
            errors=errors,
            description_placeholders={"count": str(len(self._blinds))},
        )


class MySmartBlindsOptions(OptionsFlowWithReload):
    """Choose the blinds and how often they are read."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The only screen."""
        options = self.config_entry.options
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[CONF_ENABLED]:
                return self.async_create_entry(
                    data={
                        **options,
                        CONF_ENABLED: user_input[CONF_ENABLED],
                        CONF_POLL_MINUTES: int(user_input[CONF_POLL_MINUTES]),
                    }
                )
            errors[CONF_ENABLED] = "choose_one"
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ENABLED, default=options[CONF_ENABLED]): _choose_blinds(
                        self.config_entry.data[CONF_BLINDS]
                    ),
                    vol.Required(
                        CONF_POLL_MINUTES,
                        default=str(options.get(CONF_POLL_MINUTES, DEFAULT_POLL_MINUTES)),
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[str(choice) for choice in POLL_CHOICES],
                            translation_key=CONF_POLL_MINUTES,
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                }
            ),
            errors=errors,
        )
