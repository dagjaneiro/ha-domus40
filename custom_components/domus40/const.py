"""Constants for the EFAPEL Domus40 integration."""

from __future__ import annotations

DOMAIN = "domus40"

DEFAULT_PORT = 8080
DEFAULT_SCAN_INTERVAL = 15
DEFAULT_INVERT_DIRECTION = False

CONF_INVERT_DIRECTION = "invert_direction"
CONF_SCAN_INTERVAL = "scan_interval"

MANUFACTURER = "EFAPEL"
HUB_MODEL = "Domus40 Home Server"

PLATFORMS = ["cover", "light", "switch", "scene"]
