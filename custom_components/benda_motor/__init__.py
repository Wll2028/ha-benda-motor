"""奔达摩托（奔达 App / BCD 车联网）Home Assistant 集成（非官方）。"""

from __future__ import annotations

import base64
import json
import logging
import secrets
import uuid
from datetime import timedelta
from typing import Any
from urllib.parse import urlencode

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

DOMAIN = "benda_motor"
PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.DEVICE_TRACKER]

BASE = "https://tsp.bendamotor.cn"
APP_ID = "84cff9af31c311ee9d8c080058000001"
TENANT_ID = "72e6dcd431c311eebeb3080058000001"
APP_VERSION = "1.9.1"

PUBLIC_KEY = (
    "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQCqWh/ZAMrEkXSHfujkoexAkpznoW/"
    "QZSleeULevu1LVm78NKZxTZsWecgJmbJ7BT8fvOwglVV7924Q0uEItd8ShlWG7uNstfaEV"
    "+O5/jfq66Ed6XmB7lyJVQ7ZEGRW+qJKw6zKid2HYNSw6p6UsbrILEmrN0zMGO36aQLODhkbo"
    "wIDAQAB"
)

SCAN_INTERVAL = timedelta(minutes=5)

_LOGGER = logging.getLogger(__name__)
# 每次进程启动随机生成一个 clientId（原 App 传推送 SDK clientId，仅用于消息推送）
_CLIENT_ID = uuid.uuid4().hex


def _tlv(b: bytes, o: int) -> tuple[int, int, int]:
    t = b[o]
    l = b[o + 1]
    n = 2
    if l & 0x80:
        k = l & 0x7F
        l = int.from_bytes(b[o + 2:o + 2 + k], "big")
        n = 2 + k
    return t, o + n, o + n + l


def _parse_rsa_public(pem_b64: str) -> tuple[int, int]:
    der = base64.b64decode(pem_b64)
    t, h, _ = _tlv(der, 0)          # SubjectPublicKeyInfo
    t, h2, e2 = _tlv(der, h)        # algorithm
    t, h3, e3 = _tlv(der, e2)       # BIT STRING
    bits = der[h3 + 1:e3]           # skip unused-bits byte
    t, hh, _ = _tlv(bits, 0)        # RSAPublicKey
    t, hn, nn = _tlv(bits, hh)      # modulus
    n = int.from_bytes(bits[hn:nn], "big")
    t, he, ne = _tlv(bits, nn)      # exponent
    e = int.from_bytes(bits[he:ne], "big")
    return n, e


_RSA_N, _RSA_E = _parse_rsa_public(PUBLIC_KEY)
_RSA_BYTES = (_RSA_N.bit_length() + 7) // 8


def rsa_encrypt(text: str) -> str:
    """和 App 的 JSEncrypt 一致：按 37 个字符分片做 RSA/PKCS1v1.5 加密。"""
    chunks: list[str] = []
    for i in range(0, len(text), 37):
        chunk = text[i:i + 37].encode("utf-8")
        pad_len = _RSA_BYTES - 3 - len(chunk)
        pad = bytes(
            secrets.choice(b"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
            for _ in range(pad_len)
        )
        m = b"\x00\x02" + pad + b"\x00" + chunk
        c = pow(int.from_bytes(m, "big"), _RSA_E, _RSA_N).to_bytes(_RSA_BYTES, "big")
        chunks.append(base64.b64encode(c).decode().replace("+", "%2B"))
    return ",".join(chunks)


def _base_headers() -> dict[str, str]:
    return {
        "appId": APP_ID,
        "tenantId": TENANT_ID,
        "appVersion": APP_VERSION,
        "Locale": "zh-CN",
        "Gpscorrecttype": "2",
        "user-agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 uni-app",
    }


async def api_request(
    hass: HomeAssistant,
    path: str,
    payload: Any = None,
    *,
    token: str | None = None,
    form: bool = False,
    timeout: int = 25,
) -> dict:
    """调奔达接口：请求体 RSA 加密成 {"rsaParam": "..."}。"""
    session = async_get_clientsession(hass)
    headers = _base_headers()
    if token:
        headers["x-auth-token"] = token
        headers["Cookie"] = "SHIRO_SESSION_ID=" + token

    plain = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    enc = rsa_encrypt(plain)

    if form:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        data = urlencode({"rsaParam": enc}).encode()
    else:
        headers["Content-Type"] = "application/json"
        data = json.dumps({"rsaParam": enc}).encode()

    async with session.post(
        BASE + path,
        data=data,
        headers=headers,
        timeout=aiohttp.ClientTimeout(total=timeout),
    ) as resp:
        raw = await resp.read()
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        return {"code": -1, "message": raw[:200].decode("utf-8", "replace")}


def _msg(body: dict) -> str:
    return str(body.get("message") or body.get("msg") or "")


async def async_send_sms_code(hass: HomeAssistant, phone: str) -> tuple[bool, str]:
    """先拿一次性 verifyCode，再请求发送短信验证码。"""
    try:
        acq = await api_request(
            hass,
            "/openApi/verify/acquireVerifyCode",
            {"type": "SMS_REGANDLOGIN"},
            form=True,
        )
    except Exception as err:  # noqa: BLE001
        return False, str(err)
    if str(acq.get("code")) != "200":
        return False, _msg(acq)

    verify = acq.get("data")
    try:
        res = await api_request(
            hass,
            "/openApi/send/sms/code",
            {
                "phone": phone,
                "templateId": "SMS_REGANDLOGIN",
                "verifyCode": verify,
            },
        )
    except Exception as err:  # noqa: BLE001
        return False, str(err)
    if str(res.get("code")) != "200":
        return False, _msg(res)
    return True, ""


async def async_login_by_sms(
    hass: HomeAssistant, phone: str, code: str
) -> tuple[dict[str, Any] | None, str]:
    """短信验证码登录 + 读取绑定车辆，返回要存的 config entry data。"""
    try:
        res = await api_request(
            hass,
            "/openApi/user/register/login/phone",
            {"phone": phone, "code": code, "clientId": _CLIENT_ID},
        )
    except Exception as err:  # noqa: BLE001
        return None, str(err)
    if str(res.get("code")) != "200":
        return None, _msg(res)

    data = res.get("data") or {}
    token = data.get("token") or data.get("SHIRO_SESSION_ID")
    user = data.get("user") or {}
    user_id = user.get("userId")
    if not token or not user_id:
        return None, "登录返回缺少 token/userId"

    try:
        cars = await api_request(
            hass,
            "/openApi/cars/getCarsByAppUser",
            {"pageNum": 1, "pageSize": 50, "bindUserId": user_id},
            token=token,
        )
    except Exception as err:  # noqa: BLE001
        return None, str(err)

    cars_data = cars.get("data") or {}
    car_list = cars_data.get("list") or []
    if str(cars.get("code")) != "200" or not car_list:
        return None, _msg(cars) or "没有找到绑定车辆"

    car = car_list[0]
    vin = car.get("carVin") or ""
    if not vin:
        return None, "车辆缺少 VIN"

    return {
        "phone": phone,
        "token": token,
        "user_id": user_id,
        "user_pk": user.get("id"),
        "vin": vin,
        "car_uuid": car.get("carUuid") or "",
        "terminal_id": str(car.get("terminalId") or ""),
        "car_model": car.get("carModelName") or "",
        "plate": car.get("carNo") or "",
        "nickname": car.get("nickName") or user.get("nickName") or "",
    }, ""


def _float(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f


def build_state(item: dict[str, Any]) -> dict[str, Any]:
    """把 getRecentlyDataByVins 的单车对象转成扁平 dict。"""
    lat = _float(item.get("lat"))
    lon = _float(item.get("lgTag"))
    if lat is not None and abs(lat) < 0.0001:
        lat = None
    if lon is not None and abs(lon) < 0.0001:
        lon = None

    status = str(item.get("carStatusTag") or "")
    alarm = str(item.get("alarmStatusTag") or "")
    state: dict[str, Any] = {
        "oil_percentage": _float(item.get("oilPercentage")),
        "total_mileage": _float(item.get("totalMileageTag")),
        "video_mileage": _float(item.get("videoTotalMileageTag")),
        "battery_voltage": _float(item.get("batteryVoltageTag")),
        "avg_fuel_consumption": _float(item.get("avgFuelConsumptionAStr")),
        "engine_temp": _float(item.get("selfEngineWaterTemperatureStr")),
        "speed": _float(item.get("speedTag")),
        "gear": item.get("selfGearPositionStr"),
        "drive_mode": item.get("driveModeStr"),
        "car_status": status or None,
        "gps_time": item.get("gpsDataTimeTag"),
        "online_time": item.get("onOrOfflineTimeTag"),
        "signal": item.get("signalIntensityTag"),
        "vin": item.get("vin") or None,
        "model": item.get("carModelMark") or None,
        "nickname": item.get("nickName") or None,
        "latitude": lat,
        "longitude": lon,
        "online": status == "在线",
        "acc": item.get("accStatus") == 1,
        "alarm": alarm not in ("", "无", "None", "-"),
        "tire_abnormal": any(
            bool(item.get(k))
            for k in (
                "hasFrontTireFault",
                "hasBackTireFault",
                "hasFrontTireAbnormal",
                "hasBackTireAbnormal",
                "frontTirePressureAbnormal",
                "backTirePressureAbnormal",
            )
        ),
    }
    return state


class BendaCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """定时拉取奔达实时车况。"""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=SCAN_INTERVAL)
        self.entry = entry
        self.state: dict[str, Any] = {}
        self.vin: str = entry.data["vin"]
        self.device_info = DeviceInfo(
            identifiers={(DOMAIN, self.vin)},
            name="奔达摩托",
            manufacturer="奔达摩托",
            model=entry.data.get("car_model") or "奔达",
            serial_number=self.vin,
        )

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            body = await api_request(
                self.hass,
                "/openApi/converge/getRecentlyDataByVins",
                {"vins": self.vin},
                token=self.entry.data.get("token"),
                form=True,
            )
        except Exception as err:  # noqa: BLE001
            raise UpdateFailed(f"请求奔达接口失败: {err}") from err

        try:
            code = int(body.get("code"))
        except (TypeError, ValueError):
            code = -1

        if code in (401, 403):
            raise ConfigEntryAuthFailed("奔达登录已失效，请重新验证")
        if code != 200:
            raise UpdateFailed(f"奔达接口错误 {code}: {_msg(body)}")

        data = body.get("data") or []
        if not isinstance(data, list) or not data:
            raise UpdateFailed("奔达接口没有返回车况数据")

        state = build_state(data[0])
        state["plate"] = self.entry.data.get("plate") or None
        self.state = state
        return state


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = BendaCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unloaded
