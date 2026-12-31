# EFAPEL Domus40 for Home Assistant

Local Home Assistant custom integration for the **EFAPEL Domus40 Home Server** (`HsAPI` on port `8080`). Connects directly over your LAN with no cloud required and keeps your existing Domus40 setup intact.

## Features

- **100% Local LAN Control** via the Domus40 Home Server `HsAPI` (2-step SHA-256 challenge-response authentication with automatic session renewal)
- **Roller Blinds (`cover`)**: Open, close, and 0–100% position control, live opening/closing state (`regulatorState`), optional open/close direction inversion, and room-based suggested areas
- **Dimmers (`light`)**, **Switches & Plugs (`switch`)**, and **Scenarios (`scene`)** when configured on the Home Server
- **UI Configuration**: Full Config Flow, Options Flow (polling interval & direction inversion), Reconfigure Flow, and Re-auth Flow

## Installation

### Via Home Assistant Marketplace / HACS (Recommended)
1. Open **Settings → Marketplace** (or **HACS**) → **Custom repositories**.
2. Add this repository URL with category **Integration**.
3. Download **EFAPEL Domus40 (Local)** and restart Home Assistant.
4. Go to **Settings → Devices & Services → Add Integration → EFAPEL Domus40** and enter your Home Server IP, port (`8080`), username, and password.

### Manual Installation
Copy `custom_components/domus40` into your Home Assistant `/config/custom_components/domus40` directory and restart Home Assistant.
