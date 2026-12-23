"""奔达摩托配置流程：手机号 + 短信验证码登录。"""

from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant import config_entries

from . import DOMAIN, async_login_by_sms, async_send_sms_code

_LOGGER = logging.getLogger(__name__)


def _clean_phone(value: str) -> str:
    return "".join(ch for ch in str(value) if ch.isdigit())


class BendaMotorConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """奔达摩托配置流程。"""

    VERSION = 1

    def __init__(self) -> None:
        self._phone: str | None = None
        self._target_entry: config_entries.ConfigEntry | None = None
        self._abort_reason = "reconfigure_successful"

    async def async_step_user(self, user_input=None):
        return await self._async_phone_step("user", user_input)

    async def async_step_reconfigure(self, user_input=None):
        self._target_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        self._abort_reason = "reconfigure_successful"
        return await self._async_phone_step("reconfigure", user_input)

    async def async_step_reauth(self, entry_data):
        self._target_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        self._abort_reason = "reauth_successful"
        return await self.async_step_user()

    async def _async_phone_step(self, step_id: str, user_input: dict | None):
        errors: dict[str, str] = {}
        if user_input is not None:
            phone = _clean_phone(user_input.get("phone", ""))
            if len(phone) == 11 and phone.startswith("1"):
                ok, msg = await async_send_sms_code(self.hass, phone)
                if ok:
                    self._phone = phone
                    return await self.async_step_code()
                _LOGGER.warning("发送奔达验证码失败: %s", msg)
                errors["base"] = "sms_failed"
            else:
                errors["base"] = "invalid_phone"

        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema({vol.Required("phone"): str}),
            errors=errors,
        )

    async def async_step_code(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            code = str(user_input.get("code", "")).strip()
            data, msg = await async_login_by_sms(self.hass, self._phone or "", code)
            if data:
                return await self._async_finish(data)
            _LOGGER.warning("奔达短信登录失败: %s", msg)
            errors["base"] = "invalid_code" if "没有找到" not in msg else "no_vehicle"

        return self.async_show_form(
            step_id="code",
            data_schema=vol.Schema({vol.Required("code"): str}),
            errors=errors,
            description_placeholders={"phone": self._phone or ""},
        )

    async def _async_finish(self, data: dict):
        if self._target_entry is not None:
            self.hass.config_entries.async_update_entry(self._target_entry, data=data)
            await self.hass.config_entries.async_reload(self._target_entry.entry_id)
            return self.async_abort(reason=self._abort_reason)

        await self.async_set_unique_id(data["user_id"])
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title="奔达摩托", data=data)
