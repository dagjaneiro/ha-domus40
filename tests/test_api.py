"""Unit tests for the EFAPEL Domus40 local API client."""

from __future__ import annotations

import asyncio
import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest

# Load api.py directly without importing Home Assistant
API_PATH = (
    Path(__file__).resolve().parent.parent
    / "custom_components"
    / "domus40"
    / "api.py"
)

# Provide a minimal aiohttp stub if aiohttp is not installed in the host Python
if "aiohttp" not in sys.modules:
    try:
        import aiohttp  # noqa: F401
    except ImportError:
        stub = types.ModuleType("aiohttp")

        class _ClientTimeout:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

        class _ClientError(Exception):
            pass

        stub.ClientTimeout = _ClientTimeout
        stub.ClientError = _ClientError
        stub.ClientSession = object
        sys.modules["aiohttp"] = stub

spec = importlib.util.spec_from_file_location("domus40_api", API_PATH)
assert spec and spec.loader
api = importlib.util.module_from_spec(spec)
sys.modules["domus40_api"] = api
spec.loader.exec_module(api)


class FakeHeaders(dict):
    def getall(self, key, default=None):
        val = self.get(key)
        if val is None:
            return default if default is not None else []
        return val if isinstance(val, list) else [val]


class FakeResponse:
    def __init__(self, status: int, payload, headers: dict | None = None):
        self.status = status
        self._payload = payload
        self.headers = FakeHeaders(headers or {})
        self.content_length = 0 if payload is None else 10

    async def text(self) -> str:
        return "" if self._payload is None else json.dumps(self._payload)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class FakeSession:
    def __init__(self, handler):
        self._handler = handler
        self.calls = []

    def request(self, method, url, json=None, headers=None, timeout=None):
        self.calls.append((method, url, json, dict(headers or {})))
        return self._handler(method, url, json, headers or {})


class TestDomus40Api(unittest.TestCase):
    def test_sanitize_host(self):
        self.assertEqual(api.sanitize_host("192.168.1.100"), "192.168.1.100")
        self.assertEqual(api.sanitize_host("http://192.168.1.100:8080/HsAPI"), "192.168.1.100")
        self.assertEqual(api.sanitize_host("  https://domus40.local/  "), "domus40.local")

    def test_solve_challenge_matches_double_sha256(self):
        # Double-check deterministic SHA256(challenge + SHA256(SHA256(password)))
        expected = api.sha256_hex("abc123" + api.sha256_hex(api.sha256_hex("secret")))
        self.assertEqual(api.solve_challenge("abc123", "secret"), expected)
        self.assertEqual(len(expected), 64)

    def test_open_percent_and_inversion(self):
        dev = api.Domus40Device(
            device_id=1,
            name="Sala",
            device_type="BlindsControl",
            hw_identifier="HwBlindsControlMetering",
            firmware_version="1.9.0",
            hardware_address="00124B0000000001",
            network_address="02DC",
            division_id=7,
            division_name="Sala",
            supports_level=True,
            supports_on_off=False,
            supports_metering=True,
            raw_level=87,
            switched_on=False,
            regulator_state="Stopped",
            is_protected=False,
            is_online=True,
            header_filter="Actuators",
        )
        self.assertEqual(dev.open_percent(inverted=False), 87)
        self.assertEqual(dev.open_percent(inverted=True), 13)
        self.assertEqual(dev.raw_level_for_open_percent(25, inverted=False), 25)
        self.assertEqual(dev.raw_level_for_open_percent(25, inverted=True), 75)

    def test_auth_and_snapshot_parsing(self):
        def handler(method, url, body, headers):
            if "/users/valid" in url:
                return FakeResponse(
                    200,
                    {},
                    {
                        "Set-Cookie": "JSESSIONID=sess1; Path=/; HttpOnly",
                        "X-AntiCSRF": "csrf1",
                    },
                )
            if "/authentication" in url and "challengeResponse" not in (body or {}):
                return FakeResponse(
                    401,
                    {"challenge": "CHAL"},
                    {"X-AntiCSRF": "csrf2"},
                )
            if "/authentication" in url and "challengeResponse" in (body or {}):
                assert body["csrftoken"] == "csrf2"
                assert body["challengeResponse"] == api.solve_challenge("CHAL", "pw")
                return FakeResponse(200, {"ok": True}, {"Set-Cookie": "JSESSIONID=sess2; Path=/"})
            if "/divisions/getDivisions" in url:
                return FakeResponse(200, [{"id": 7, "name": "Sala"}])
            if "/devices/getDevices" in url:
                return FakeResponse(
                    200,
                    [
                        {
                            "id": 31,
                            "hardwareAddress": "00124B0000000002",
                            "type": "BlindsControl",
                            "hwIdentifier": "HwBlindsControlMetering",
                            "firmwareVersion": "1.9.0",
                            "division": 7,
                            "displayName": "Sala Varanda",
                            "capLevel": True,
                            "capOnOff": False,
                            "capMetering": True,
                            "levelPercentage": 87,
                            "switchedOn": False,
                            "regulatorState": "Stopped",
                            "state": "Online",
                            "headerFilter": "Actuators",
                        },
                        {
                            "id": 32,
                            "hardwareAddress": "00124B0000000002",
                            "type": "BlindsControl",
                            "division": 7,
                            "displayName": "Sala Varanda",
                            "capLevel": False,
                            "capOnOff": False,
                            "headerFilter": "Switches",
                        },
                    ],
                )
            if "/scenarios" in url:
                return FakeResponse(200, [{"id": 1, "name": "Bom Dia"}])
            raise AssertionError(f"Unexpected call: {method} {url}")

        session = FakeSession(handler)
        client = api.Domus40Client(session, "192.168.1.100", 8080, "admin", "pw")
        snap = asyncio.run(client.async_fetch_snapshot())

        self.assertEqual(len(snap.blinds), 1)
        self.assertEqual(snap.blinds[31].name, "Sala Varanda")
        self.assertEqual(snap.blinds[31].division_name, "Sala")
        self.assertEqual(snap.blinds[31].raw_level, 87)
        self.assertEqual(len(snap.scenarios), 1)
        self.assertEqual(snap.scenarios[1].name, "Bom Dia")


if __name__ == "__main__":
    unittest.main()
