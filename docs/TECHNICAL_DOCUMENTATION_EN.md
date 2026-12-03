# Smart-Linux — Technical Documentation (EN)

> **Project Name:** Smart-Linux (`smart-linux`)  
> **Application Version:** `0.1.1`  
> **Application ID:** `io.github.ihusky02.smartlinux`  
> **License:** `GPL-3.0-only`  
> **Technology Stack:** Python 3.11+, GTK 4.0, Libadwaita 1 (`PyGObject`), `cryptography`  
> **Last Updated:** 2026-12-02

---

## 1. Purpose & System Overview

**Smart-Linux** is a modular Ubuntu (Linux) desktop application designed as a native communication bridge between a desktop computer and a smartphone running **Ubuntu Touch** (Lomiri / `oFono` / `nuntium`).

The application follows a clean plugin-based architecture with strict separation between the GTK4 / Libadwaita presentation layer, module services, transport abstraction (`UbuntuTouchBridge`), pairing & cryptography (`skeyx`), localization (`i18n`), and persistent user preferences.

---

## 2. Currently Working Components (Feature Status Matrix)

The table below reflects the verified current state of every implemented subsystem:

| Area / Component | Status | Current Behavior |
| --- | --- | --- |
| **GTK4 / Libadwaita Main Shell** (`smartlinux/app.py`) | **Fully Working** | Main `Smart-Linux` window, left sidebar with device card and active modules list, top navigation bar, `Adw.ToastOverlay` notifications, live theme switching, and live runtime language reloading. |
| **Unified Messages — SMS + MMS Attachments** (`modules/sms/`, `modules/mms/`) | **Working (local / simulated bridge)** | Conversation thread list, thread search, sending text messages with `:shortcode:` emoji expansion, attaching multiple files up to 15 MB (size & MIME validation, image thumbnail previews, attachment removal), and one-click voice call dispatch. |
| **Voice Calls & T9 Dialer** (`modules/calls/`) | **Working (local / simulated bridge)** | Full T9 numeric keypad, placing/answering/rejecting/ending calls, live active call duration timer, session call log with one-click redial, and an incoming call simulator button. |
| **Contacts** (`modules/contacts/`) | **Working (local / simulated bridge)** | Address book with live search by name or phone number, multi-number selection (`Gtk.DropDown`), and instant dispatch to Messages or Calls via `EventBus`. |
| **Emoji Module** (`modules/emoji/`) | **Fully Working** | Searchable emoji picker popover embedded in the message composer, category filtering, `:shortcode:` expansion before sending, and persistent recent emoji history (`~/.config/smartlinux/recent_emojis.json`). |
| **QR Pairing & Encrypted `skeyx` Store** (`core/qrcode_svg.py`, `core/skeyx.py`, `core/pairing.py`, `modules/pairing/`) | **Fully Working (end-to-end)** | Zero-dependency ISO/IEC 18004 QR SVG encoder, background HTTP pairing server, `X25519` key exchange, MAC-bound `HKDF-SHA256` key derivation, encrypted atomic storage (`AES-256-GCM` + `Argon2id`) inside `skeyx/` (`0700`/`0600`), mutual `PAIR_ACK`, rollback protection, and built-in UT phone pairing simulator. |
| **Key Deletion & Fresh OS Reinstall Recovery** (`core/skeyx.py`, `core/pairing.py`) | **Fully Working** | Secure random-overwrite key deletion (`_secure_unlink`), `key_generation` rotation on re-pairing after a fresh Ubuntu or Ubuntu Touch OS reinstall, `PAIR_KEY_UNKNOWN` / `PAIR_KEY_MISMATCH` detection (`/api/v1/pair/verify`), authenticated remote unpair (`DELETE /api/v1/pair`), and corrupted `.skeyx` recovery. |
| **Settings Section, Color Themes & Dark/Light Mode** (`core/settings.py`, `modules/settings/`, `styles/theme.css`) | **Fully Working** | Main-window Settings section with 4 color themes (Peach, Ubuntu Touch Blue, Sage, Slate), Light / Dark / System mode, `skeyx` key management & reset, About/Version card, persisted in `~/.config/smartlinux/settings.json`. |
| **Internationalization (Standalone Language Packs)** (`core/i18n.py`, `locales/*.json`) | **Fully Working** | **Interface Language** dropdown (`Gtk.DropDown`) loading standalone JSON packs for **Polish (`pl`)**, **English (`en`)**, and **Russian (`ru`)**; translates the entire UI live without restarting and persists across sessions. |
| **Live Ubuntu Touch Companion Daemon** (`core/bridge.py`) | **Planned (client abstraction ready)** | `UbuntuTouchBridge` interface and `HttpUbuntuTouchBridge` HTTP/JSON client are implemented with automatic fallback to `MockUbuntuTouchBridge`; the Ubuntu Touch device-side daemon (`Smart-Linux Touch`) is the next project phase. |

---

## 3. System Architecture

### 3.1. Architecture Diagram

```text
+-------------------------------------------------------------------------+
|                     SmartLinuxApp (Adw.Application)                     |
|                     SmartLinuxWindow (Adw.ApplicationWindow)            |
+-------------------------------------------------------------------------+
        |                         |                          |
        v                         v                          v
+----------------+      +-------------------+      +----------------------+
| ModuleRegistry |<---->|     EventBus      |<---->|      AppContext      |
|  (SmartModule) |      | (Typed Pub/Sub)   |      | (DI: bridge, events, |
+----------------+      +-------------------+      |  toast, navigate)    |
        |                                          +----------------------+
        | registers feature modules
        +---> SmsModule       (nav: Messages — SMS + MMS attachments)
        +---> MmsModule       (service: MIME/15 MB validation, MMS dispatch)
        +---> CallsModule     (nav: Calls — T9 dialer, active call timer)
        +---> ContactsModule  (nav: Contacts — address book, multi-number)
        +---> EmojiModule     (service: emoji popover, :shortcode:, recents)
        +---> PairingModule   (nav: Pairing — QR code, HTTP server, skeyx)
        +---> SettingsModule  (nav: Settings — language, themes, keys, about)
                                      |
        +-----------------------------+-----------------------------+
        v                             v                             v
+------------------+        +-------------------+        +--------------------+
| UbuntuTouchBridge|        | Pairing & skeyx   |        |  i18n & Settings   |
| - MockBridge     |        | - qrcode_svg.py   |        |  - locales/pl.json |
| - HttpBridge     |        | - skeyx.py        |        |  - locales/en.json |
+------------------+        | - pairing.py      |        |  - locales/ru.json |
                            +-------------------+        |  - settings.json   |
                                                         +--------------------+
```

### 3.2. Repository Layout

```text
SmartLinux/
├── run.py                                  # Quick application launcher
├── pyproject.toml                          # Project metadata (`smart-linux`) & package-data
├── README.md                               # Quickstart guide
├── docs/
│   ├── TECHNICAL_DOCUMENTATION_PL.md       # Technical documentation (Polish)
│   └── TECHNICAL_DOCUMENTATION_EN.md       # Technical documentation (English)
├── smartlinux/
│   ├── __init__.py                         # `__version__ = "0.1.1"`
│   ├── app.py                              # `SmartLinuxApp` and `SmartLinuxWindow`
│   ├── assets/icons/hicolor/scalable/actions/
│   │   ├── smartlinux-emoji-symbolic.svg   # Bundled symbolic SVG emoji icon
│   │   └── smartlinux-paperclip-symbolic.svg # Bundled symbolic SVG attachment icon
│   ├── core/
│   │   ├── bridge.py                       # `UbuntuTouchBridge`, Mock + HTTP client stub
│   │   ├── i18n.py                         # `LanguageManager` and `t()` helper
│   │   ├── icons.py                        # SVG icon registry & Gdk.Texture builders
│   │   ├── models.py                       # Shared domain dataclasses
│   │   ├── module_base.py                  # Abstract `SmartModule` contract
│   │   ├── pairing.py                      # QR protocol, `DesktopPairingServer`, `PhonePairingClient`
│   │   ├── qrcode_svg.py                   # Pure-Python ISO/IEC 18004 QR → SVG encoder
│   │   ├── registry.py                     # `ModuleRegistry`, `EventBus`, `AppContext`
│   │   ├── settings.py                     # `SettingsStore`, `AppSettings`, 4 theme definitions
│   │   └── skeyx.py                        # MAC-HKDF derivation & encrypted `skeyx` store
│   ├── locales/
│   │   ├── pl.json                         # Language pack: Polish
│   │   ├── en.json                         # Language pack: English
│   │   └── ru.json                         # Language pack: Russian
│   ├── modules/
│   │   ├── calls/                          # Voice Calls module (`module.py`, `service.py`)
│   │   ├── contacts/                       # Contacts module (`module.py`, `service.py`)
│   │   ├── emoji/                          # Emoji module (`catalog.py`, `module.py`, `service.py`)
│   │   ├── mms/                            # MMS service module (`module.py`, `service.py`)
│   │   ├── pairing/                        # QR Pairing module (`module.py`, `settings_dialog.py`)
│   │   ├── settings/                       # Settings module (`module.py`)
│   │   └── sms/                            # Unified Messages module (`module.py`, `service.py`)
│   └── styles/
│       └── theme.css                       # GTK4 stylesheets for all 4 themes (light + dark)
└── tests/
    ├── test_i18n.py                        # Language pack loading & key parity tests
    ├── test_pairing_skeyx.py               # Crypto, QR pairing & OS-reinstall recovery tests
    └── test_settings.py                    # Settings persistence & theme validation tests
```

### 3.3. Module Lifecycle & Inter-Module Communication (`EventBus`)

Every feature module inherits from `SmartModule` (`smartlinux/core/module_base.py`) and implements:
- `on_initialize()` — subscribes to `EventBus` events once at application startup.
- `build_view()` — constructs the GTK4 widget subtree (invoked on startup and during live language switching; business state lives in module services and is preserved across UI rebuilds).
- `get_title()` — returns the localized display title (`t("nav.*")`).
- `on_activated()` — refreshes dynamic state when the user enters the tab.
- `on_shutdown()` — cleans up timers, background HTTP servers, and resources on exit.

Key `EventBus` topics:
- `sms.open_recipient(phone_number, contact_name)` — focuses or starts a thread for a contact.
- `calls.dial_number(phone_number, contact_name)` — initiates an outgoing call from another module.
- `calls.incoming(phone_number, contact_name)` — dispatches an incoming call alert.
- `device.paired(record)` / `device.unpaired(pair_id)` — updates the sidebar device card and Settings key list.
- `appearance.changed(settings)` — applies color theme and light/dark/system scheme immediately.
- `language.changed(language)` — rebuilds the UI live in the newly selected language pack.

---

## 4. Detailed Subsystem Specifications

### 4.1. Cryptography, QR Pairing & Encrypted `skeyx` Key Store

The pairing subsystem (`smartlinux/core/qrcode_svg.py`, `smartlinux/core/skeyx.py`, `smartlinux/core/pairing.py`) implements end-to-end authenticated pairing resilient to eavesdropping and OS reinstalls:

1. **Pure-Python QR Code Encoder (`qrcode_svg.py`):**
   - Self-contained **ISO/IEC 18004** encoder (UTF-8 Byte mode, Versions 1–16, ECC Levels `L` and `M`, GF(256) Reed-Solomon parity generation, 8-mask penalty evaluation, format and version info bits).
   - Outputs crisp `<svg>` rendered directly into GTK4 via `Gdk.Texture.new_from_bytes(...)` with zero external QR dependencies.
2. **QR Payload (`QrPairingPayload`):**
   - Compact JSON carrying protocol version (`v: 1`), single-use `session_id`, PC hostname, LAN IP and pairing server port, detected hardware MAC address (`detect_local_mac()`), ephemeral **ECDH X25519** public key, random 256-bit `qr_nonce`, and expiration timestamp (`TTL = 120 s`).
3. **MAC-Bound Key Derivation (`derive_pair_keys`):**
   - Both devices normalize and lexicographically sort both MAC addresses: `mac_pair = sort(mac_pc, mac_phone) -> "MAC1|MAC2"`.
   - Salt: `salt = SHA-256("SmartLinux-MAC-BIND|" + mac_pair)`.
   - Input key material: `ikm = X25519_shared_secret || qr_nonce`.
   - **HKDF-SHA256** derives three distinct 256-bit keys:
     - `master_key` (`info = "SmartLinux-skeyx-v1"`),
     - `auth_key` (`info = "SmartLinux-auth-v1"` — HMAC-SHA256 API signatures & `PAIR_ACK`),
     - `enc_key` (`info = "SmartLinux-enc-v1"` — payload encryption),
     - `pair_id = SHA-256(mac_pair)[:16]`.
4. **Encrypted At-Rest `skeyx` Store (`SkeyxStore`):**
   - Desktop path: `~/.config/smartlinux/skeyx/` (directory mode `0700`, file mode `0600`).
   - Ubuntu Touch / demo phone path: `~/.local/share/smartlinux.ihusky02/skeyx/`.
   - File format `pair_<pair_id>.skeyx` (`schema: "smartlinux.skeyx.v1"`):
     - Encrypted with **AES-256-GCM** using associated data (`AAD = schema|pair_id|mac_pair_hash`).
     - File Key-Encryption Key (KEK) derived via **Argon2id** (`64 MiB`, random 16-byte per-file salt) from a local device vault secret (`.device_vault.seed` + `/etc/machine-id`), falling back to `Scrypt` on older `cryptography` builds.
     - Writes are **atomic** (`.tmp` → `fsync` → `chmod 600` → `os.replace`); deletions securely overwrite files with random bytes before unlinking (`_secure_unlink`).
5. **Key Deletion & Fresh OS Reinstall Recovery (PC or Phone):**
   - Every paired record tracks a monotonic **`key_generation`** counter.
   - Scanning a fresh QR code after wiping/reinstalling either Ubuntu (PC) or Ubuntu Touch (phone) cleanly rotates the key (`key_generation = max(pc_gen, phone_gen) + 1`), immediately invalidating the previous key.
   - During rotation, the previous confirmed record is retained in memory so any failure or `/rollback` prior to `PAIR_ACK` restores the prior working key.
   - Undecryptable `.skeyx` files (e.g., restored from backup onto a fresh OS with a new `/etc/machine-id`) are surfaced by `list_corrupted_files()` and cleanly overwritten on re-pairing or Settings reset.

### 4.2. Implemented Pairing HTTP API (`DesktopPairingServer`)

| Method | Endpoint | Authentication | Description |
| --- | --- | --- | --- |
| `POST` | `/api/v1/pair/complete` | `nonce_proof` (HMAC over `qr_nonce`) | Validates TTL & single-use session, performs X25519 + MAC-HKDF, persists pending `pair_<id>.skeyx`, returns `pc_ack_hmac` and `key_generation`. |
| `POST` | `/api/v1/pair/ack` | `phone_ack_hmac` | Confirms phone-side `skeyx` persistence and promotes desktop record to `confirmed = True`. |
| `POST` | `/api/v1/pair/rollback` | `pair_id` | Reverts an incomplete pairing handshake (restoring prior key on rotation or removing pending key). |
| `POST` | `/api/v1/pair/verify` | HMAC headers (`X-SmartLinux-*`) | Verifies key match within a ±30 s timestamp window; returns `verified` or `401` with `PAIR_KEY_UNKNOWN`, `PAIR_KEY_MISMATCH`, or `PAIR_KEY_CORRUPTED` (`repair_required: true`). |
| `DELETE` | `/api/v1/pair` | HMAC headers (`X-SmartLinux-*`) | Authenticated remote unpair triggered from peer Settings — wipes `.skeyx` and starts a new QR session. |

Post-pairing request authentication headers:
- `X-SmartLinux-Pair-Id`
- `X-SmartLinux-Timestamp` (UTC Unix timestamp, ±30 s skew limit)
- `X-SmartLinux-Nonce`
- `X-SmartLinux-Signature`: `HMAC-SHA256(auth_key, METHOD|PATH|TIMESTAMP|NONCE|SHA256(BODY))`

### 4.3. Settings, Multi-Theme System & Language Packs (`i18n`)

- **Settings file:** `~/.config/smartlinux/settings.json` (`theme`, `color_scheme`, `language`).
- **Color Themes (`smartlinux/styles/theme.css`):**
  - `peach` (Peach — default),
  - `ocean` (Ubuntu Touch Blue),
  - `sage` (Sage),
  - `slate` (Slate).
  Each theme defines both light and `.dark-mode` palettes and integrates with `Adw.StyleManager` (`FORCE_LIGHT`, `FORCE_DARK`, `DEFAULT` reacting to `notify::dark`).
- **Language Packs (`smartlinux/locales/*.json`):**
  - Currently bundled: `pl.json` (Polish), `en.json` (English), `ru.json` (Russian) — 135+ strings per pack with strict automated key-parity verification.
  - **Adding a new language:** drop a new `smartlinux/locales/<code>.json` file with the same schema (`code`, `name`, `native_name`, `strings`). `LanguageManager` discovers it automatically and displays it in the **Interface Language** dropdown.

---

## 5. Local Runtime Data Locations

| Path | Contents | Permissions |
| --- | --- | --- |
| `~/.config/smartlinux/settings.json` | Active theme, light/dark/system scheme, and interface language | User default |
| `~/.config/smartlinux/recent_emojis.json` | Up to 12 most recently used emojis | User default |
| `~/.config/smartlinux/skeyx/` | Encrypted paired device keys (`pair_<id>.skeyx`) and `.device_vault.seed` | Dir `0700`, files `0600` |
| `~/.local/share/smartlinux.ihusky02/skeyx/` | Simulated Ubuntu Touch phone key store (created by *Simulate UT Phone*) | Dir `0700`, files `0600` |

---

## 6. Requirements, Running & Automated Testing

### 6.1. System Dependencies (Ubuntu)

```bash
sudo apt install -y python3-gi python3-gi-cairo python3-cryptography gir1.2-gtk-4.0 gir1.2-adw-1
```

### 6.2. Running the Application

```bash
cd /home/user/desktop/SmartLinux
python3 run.py
```

### 6.3. Automated Test Suite

16 unit and end-to-end integration tests (`unittest`):

```bash
python3 -W default -m unittest discover -s tests -v
```

Coverage summary:
- `tests/test_pairing_skeyx.py` (9 tests): MAC normalization & order-independence, MAC-bound HKDF derivation, QR matrix/SVG generation, full end-to-end QR pairing with dual encrypted `skeyx` creation, `0700`/`0600` permissions, expired & replay QR rejection, fresh PC & phone OS reinstall recovery, corrupted `.skeyx` recovery, authenticated remote unpair (`DELETE /api/v1/pair`), and `allow_repair=False` enforcement.
- `tests/test_settings.py` (4 tests): default loading, theme & dark-mode persistence, invalid value normalization, and unique theme IDs.
- `tests/test_i18n.py` (3 tests): `pl`/`en`/`ru` pack loading with exact key parity, static verification that every `t("...")` key used across `smartlinux/` exists in all packs, runtime language switching, and persistence.
