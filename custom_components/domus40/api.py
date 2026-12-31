"""Local HTTP client for the EFAPEL Domus40 Home Server (HsAPI)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import hashlib
import json
import time
from typing import Any

import aiohttp

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=15, connect=8)

BLIND_TYPE_HINTS = ("blind", "shutter", "curtain", "estore")
LIGHT_TYPES = {"lightingregulator"}
SWITCH_TYPES = {"onoffcommuter", "onoffcommuter2", "plug", "plugsocket", "plugwall"}


class Domus40Error(Exception):
    """Base error for Domus40 API failures."""


class Domus40AuthError(Domus40Error):
    """Authentication failed (bad credentials or rejected session)."""


class Domus40ConnectionError(Domus40Error):
    """Unable to reach the Domus40 Home Server."""


@dataclass(slots=True)
class Domus40Device:
    """Normalized actuator/device returned by the Domus40 Home Server."""

    device_id: int
    name: str
    device_type: str
    hw_identifier: str | None
    firmware_version: str | None
    hardware_address: str | None
    network_address: str | None
    division_id: int | None
    division_name: str | None
    supports_level: bool
    supports_on_off: bool
    supports_metering: bool
    raw_level: int  # 0..100 as reported by the Home Server
    switched_on: bool
    regulator_state: str | None  # e.g. "Stopped", "GoingUp", "GoingDown"
    is_protected: bool
    is_online: bool
    header_filter: str

    @property
    def unique_key(self) -> str:
        """Stable unique key across reloads."""
        if self.hardware_address:
            return f"{self.hardware_address}_{self.device_id}"
        return str(self.device_id)

    @property
    def is_blind(self) -> bool:
        """Return True if this device is a roller blind/shutter controller."""
        lower = self.device_type.lower()
        return any(hint in lower for hint in BLIND_TYPE_HINTS)

    @property
    def is_light(self) -> bool:
        """Return True if this device is a dimmer/lighting regulator."""
        return self.device_type.lower() in LIGHT_TYPES

    @property
    def is_switch(self) -> bool:
        """Return True if this device is an on/off switch or smart plug."""
        return self.device_type.lower() in SWITCH_TYPES

    def open_percent(self, inverted: bool) -> int:
        """Return opening percentage (0 = closed, 100 = open)."""
        clamped = max(0, min(100, self.raw_level))
        return (100 - clamped) if inverted else clamped

    def raw_level_for_open_percent(self, open_percent: int, inverted: bool) -> int:
        """Convert HA opening percentage into Home Server raw level."""
        clamped = max(0, min(100, open_percent))
        return (100 - clamped) if inverted else clamped


@dataclass(slots=True)
class Domus40Scenario:
    """A Domus40 scenario (scene) configured on the Home Server."""

    scenario_id: int
    name: str


@dataclass(slots=True)
class Domus40Snapshot:
    """Complete state snapshot from the Domus40 Home Server."""

    divisions: dict[int, str]
    blinds: dict[int, Domus40Device]
    lights: dict[int, Domus40Device]
    switches: dict[int, Domus40Device]
    scenarios: dict[int, Domus40Scenario]
    total_device_count: int


def sanitize_host(host: str) -> str:
    """Strip scheme, path, and port if the user pasted a URL."""
    value = host.strip()
    for prefix in ("http://", "https://"):
        if value.lower().startswith(prefix):
            value = value[len(prefix) :]
    if "/" in value:
        value = value.split("/", 1)[0]
    if ":" in value:
        value = value.split(":", 1)[0]
    return value.strip()


def sha256_hex(text: str) -> str:
    """Return lowercase SHA-256 hex digest."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def solve_challenge(challenge: str, password: str) -> str:
    """Solve Domus40 challenge: SHA256(challenge + SHA256(SHA256(password)))."""
    return sha256_hex(challenge + sha256_hex(sha256_hex(password)))


def _parse_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return round(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def _extract_jsessionid(headers: Any) -> str | None:
    getall = getattr(headers, "getall", None)
    cookies = getall("Set-Cookie", []) if callable(getall) else []
    if not cookies and "Set-Cookie" in headers:
        cookies = [headers["Set-Cookie"]]
    for raw in cookies:
        if "JSESSIONID=" in raw:
            rest = raw.split("JSESSIONID=", 1)[1]
            token = rest.split(";", 1)[0].split(",", 1)[0].strip()
            if token:
                return token
    return None


def _dedupe_by_hw(devices: list[Domus40Device]) -> list[Domus40Device]:
    """Deduplicate sibling endpoints sharing a hardwareAddress, preferring progressive level."""
    by_hw: dict[str, list[Domus40Device]] = {}
    result: list[Domus40Device] = []
    for dev in devices:
        if dev.hardware_address:
            by_hw.setdefault(dev.hardware_address, []).append(dev)
        else:
            result.append(dev)

    for group in by_hw.values():
        if len(group) == 1:
            result.append(group[0])
        else:
            progressive = [d for d in group if d.supports_level]
            if progressive:
                result.extend(progressive)
            else:
                result.extend(group)
    return result


class Domus40Client:
    """Async local client for the EFAPEL Domus40 Home Server (`http://<host>:8080/HsAPI`)."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        username: str,
        password: str,
    ) -> None:
        self._session = session
        self._host = sanitize_host(host)
        self._port = port
        self._username = username.strip()
        self._password = password
        self._jsessionid: str | None = None
        self._csrf_token: str | None = None
        self._authenticated = False
        self._auth_lock = asyncio.Lock()

    @property
    def base_url(self) -> str:
        """Return base HsAPI URL."""
        return f"http://{self._host}:{self._port}/HsAPI"

    def reset_session(self) -> None:
        """Clear cached authentication state."""
        self._jsessionid = None
        self._csrf_token = None
        self._authenticated = False

    async def async_authenticate(self) -> None:
        """Perform 2-step SHA-256 challenge-response login."""
        async with self._auth_lock:
            await self._authenticate_locked()

    async def _ensure_authenticated(self) -> None:
        if self._authenticated and self._jsessionid:
            return
        async with self._auth_lock:
            if self._authenticated and self._jsessionid:
                return
            await self._authenticate_locked()

    async def _authenticate_locked(self) -> None:
        self.reset_session()

        # Step 0: Prime JSESSIONID cookie and X-AntiCSRF header
        ts = int(time.time() * 1000)
        await self._raw_request("GET", f"/users/valid?_={ts}")

        # Step 1: Request challenge
        stage1_body: dict[str, Any] = {"username": self._username}
        if self._csrf_token:
            stage1_body["csrftoken"] = self._csrf_token

        status1, data1, headers1 = await self._raw_request(
            "POST", "/authentication", stage1_body
        )
        if 200 <= status1 < 300:
            self._authenticated = True
            return

        if status1 == 403:
            raise Domus40AuthError(
                headers1.get("Warning") or "Authentication rejected by Domus40 Home Server"
            )

        if status1 != 401 or not isinstance(data1, dict) or not data1.get("challenge"):
            raise Domus40Error(f"Unexpected auth challenge response: HTTP {status1}")

        # Step 2: Solve challenge
        solved = solve_challenge(str(data1["challenge"]), self._password)
        stage2_body: dict[str, Any] = {
            "username": self._username,
            "challengeResponse": solved,
        }
        if self._csrf_token:
            stage2_body["csrftoken"] = self._csrf_token

        status2, _data2, headers2 = await self._raw_request(
            "POST", "/authentication", stage2_body
        )
        if 200 <= status2 < 300:
            self._authenticated = True
            return

        if status2 in (401, 403):
            raise Domus40AuthError(
                headers2.get("Warning") or "Invalid username or password"
            )

        raise Domus40Error(f"Unexpected authentication response: HTTP {status2}")

    async def _request_authenticated(
        self,
        method: str,
        path_and_query: str,
        body: dict[str, Any] | None = None,
    ) -> Any:
        await self._ensure_authenticated()

        status, data, headers = await self._raw_request(method, path_and_query, body)
        if status in (401, 403):
            # Session likely expired; re-authenticate once and retry
            async with self._auth_lock:
                await self._authenticate_locked()
            status, data, headers = await self._raw_request(method, path_and_query, body)
            if status in (401, 403):
                raise Domus40AuthError(
                    headers.get("Warning") or "Domus40 rejected credentials after re-auth"
                )

        if not (200 <= status < 300):
            raise Domus40Error(f"Domus40 HTTP {status} for {method} {path_and_query}")

        return data

    async def _raw_request(
        self,
        method: str,
        path_and_query: str,
        body: dict[str, Any] | None = None,
    ) -> tuple[int, Any, Any]:
        if not self._host:
            raise Domus40ConnectionError("Missing Domus40 host")

        url = f"{self.base_url}{path_and_query}"
        headers: dict[str, str] = {"Accept": "application/json"}
        if self._jsessionid:
            headers["Cookie"] = f"JSESSIONID={self._jsessionid}"
        if body is not None:
            headers["Content-Type"] = "application/json"

        try:
            async with self._session.request(
                method,
                url,
                json=body,
                headers=headers,
                timeout=REQUEST_TIMEOUT,
            ) as resp:
                self._capture_headers(resp.headers)
                if resp.content_length == 0:
                    payload: Any = None
                else:
                    text = await resp.text()
                    if not text:
                        payload = None
                    else:
                        try:
                            payload = json.loads(text)
                        except json.JSONDecodeError:
                            payload = text
                return resp.status, payload, resp.headers
        except (aiohttp.ClientError, TimeoutError) as err:
            raise Domus40ConnectionError(
                f"Cannot reach Domus40 Home Server at {self._host}:{self._port}: {err}"
            ) from err

    def _capture_headers(self, headers: Any) -> None:
        csrf = headers.get("X-AntiCSRF")
        if csrf:
            self._csrf_token = csrf
        jsessionid = _extract_jsessionid(headers)
        if jsessionid:
            self._jsessionid = jsessionid

    async def async_fetch_snapshot(self) -> Domus40Snapshot:
        """Fetch divisions, devices, and scenarios from the Home Server."""
        divisions: dict[int, str] = {}
        try:
            raw_divs = await self._request_authenticated(
                "GET",
                "/divisions/getDivisions?showEmpty=true&orderBy=DIVISION_NAME&order=AscNoCase",
            )
            if isinstance(raw_divs, list):
                for div in raw_divs:
                    if not isinstance(div, dict):
                        continue
                    div_id = _parse_int(div.get("id"))
                    div_name = div.get("name")
                    if div_id is not None and div_id >= 0 and isinstance(div_name, str) and div_name.strip():
                        divisions[div_id] = div_name.strip()
        except Domus40AuthError:
            raise
        except Domus40Error:
            # Divisions are helpful for areas, not strictly fatal if unavailable
            divisions = {}

        raw_devices = await self._request_authenticated(
            "GET",
            "/devices/getDevices?orderBy=DEV_SET_DISPLAY_NAME&order=AscNoCase",
        )
        if not isinstance(raw_devices, list):
            raise Domus40Error("Unexpected devices payload from Domus40 Home Server")

        blinds_list: list[Domus40Device] = []
        lights_list: list[Domus40Device] = []
        switches_list: list[Domus40Device] = []

        for raw in raw_devices:
            if not isinstance(raw, dict):
                continue
            dev_id = _parse_int(raw.get("id"))
            if dev_id is None:
                continue

            dev_type = str(raw.get("type") or "")
            display_name = (raw.get("displayName") or "").strip() if isinstance(raw.get("displayName"), str) else ""
            hw_addr = raw.get("hardwareAddress") if isinstance(raw.get("hardwareAddress"), str) else None
            net_addr = raw.get("networkAddress") if isinstance(raw.get("networkAddress"), str) else None
            hw_ident = raw.get("hwIdentifier") if isinstance(raw.get("hwIdentifier"), str) else None
            fw_ver = raw.get("firmwareVersion") if isinstance(raw.get("firmwareVersion"), str) else None
            name = display_name or hw_addr or f"Domus40 {dev_id}"

            div_id = _parse_int(raw.get("division"))
            div_name = divisions.get(div_id) if div_id is not None else None

            cap_level = bool(raw.get("capLevel", False))
            cap_on_off = bool(raw.get("capOnOff", False))
            cap_metering = bool(raw.get("capMetering", False))
            header_filter = str(raw.get("headerFilter") or "")

            switched_on_raw = raw.get("switchedOn")
            level_pct = _parse_int(raw.get("levelPercentage"))
            if level_pct is None:
                level_pct = 100 if switched_on_raw is True else 0
            level_pct = max(0, min(100, level_pct))
            switched_on = bool(switched_on_raw) if isinstance(switched_on_raw, bool) else (level_pct > 0)

            reg_state = raw.get("regulatorState") if isinstance(raw.get("regulatorState"), str) else None
            is_protected = bool(raw.get("protect", False))
            state_str = str(raw.get("state") or "").lower()
            is_online = state_str not in ("offline", "disconnected", "unreachable")

            is_actuator = (cap_level or cap_on_off) and (
                not header_filter or header_filter.lower() == "actuators"
            )
            if not is_actuator:
                continue

            device = Domus40Device(
                device_id=dev_id,
                name=name,
                device_type=dev_type,
                hw_identifier=hw_ident,
                firmware_version=fw_ver,
                hardware_address=hw_addr,
                network_address=net_addr,
                division_id=div_id,
                division_name=div_name,
                supports_level=cap_level,
                supports_on_off=cap_on_off,
                supports_metering=cap_metering,
                raw_level=level_pct,
                switched_on=switched_on,
                regulator_state=reg_state,
                is_protected=is_protected,
                is_online=is_online,
                header_filter=header_filter,
            )

            if device.is_blind:
                blinds_list.append(device)
            elif device.is_light:
                lights_list.append(device)
            elif device.is_switch:
                switches_list.append(device)

        blinds_list = _dedupe_by_hw(blinds_list)
        blinds = {d.device_id: d for d in blinds_list}
        lights = {d.device_id: d for d in lights_list}
        switches = {d.device_id: d for d in switches_list}

        scenarios: dict[int, Domus40Scenario] = {}
        try:
            raw_scenarios = await self._request_authenticated(
                "GET", "/scenarios?orderBy=SCENARIO_NAME"
            )
            if isinstance(raw_scenarios, list):
                for item in raw_scenarios:
                    if not isinstance(item, dict):
                        continue
                    sc_id = _parse_int(item.get("id"))
                    sc_name = item.get("name") or item.get("displayName")
                    if sc_id is not None and isinstance(sc_name, str) and sc_name.strip():
                        scenarios[sc_id] = Domus40Scenario(
                            scenario_id=sc_id,
                            name=sc_name.strip(),
                        )
        except Domus40AuthError:
            raise
        except Domus40Error:
            # Some firmwares or configurations may not expose scenarios
            scenarios = {}

        return Domus40Snapshot(
            divisions=divisions,
            blinds=blinds,
            lights=lights,
            switches=switches,
            scenarios=scenarios,
            total_device_count=len(raw_devices),
        )

    async def async_set_device_level(self, device_id: int, level: int) -> None:
        """Set a device's level (0..100)."""
        clamped = max(0, min(100, int(level)))
        await self._request_authenticated(
            "PUT",
            f"/devices/{device_id}/state",
            {"level": clamped},
        )

    async def async_execute_scenario(self, scenario_id: int) -> None:
        """Execute a Domus40 scenario by ID."""
        await self._request_authenticated(
            "POST",
            f"/scenarios/{scenario_id}/execute",
            {},
        )
