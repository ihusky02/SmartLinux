# Smart-Linux — Dokumentacja Techniczna (PL)

> **Nazwa projektu:** Smart-Linux (`smart-linux`)  
> **Wersja aplikacji:** `0.1.1`  
> **Identyfikator aplikacji (App ID):** `io.github.ihusky02.smartlinux`  
> **Licencja:** `GPL-3.0-only`  
> **Stos technologiczny:** Python 3.11+, GTK 4.0, Libadwaita 1 (`PyGObject`), `cryptography`  
> **Data aktualizacji:** 2026-12-02

---

## 1. Cel i ogólny opis systemu

**Smart-Linux** to modułowa aplikacja desktopowa dla systemu Ubuntu (Linux), zaprojektowana jako natywny mostek komunikacyjny pomiędzy komputerem a smartfonem działającym pod kontrolą **Ubuntu Touch** (Lomiri / `oFono` / `nuntium`).

Aplikacja została zbudowana w architekturze wtyczkowej (modułowej), z wyraźnym rozdzieleniem warstwy prezentacji (GTK4 / Libadwaita), logiki usługowej, warstwy transportu (`UbuntuTouchBridge`), kryptografii (`skeyx`), lokalizacji (`i18n`) oraz konfiguracji użytkownika.

---

## 2. Co obecnie działa (Macierz statusu funkcjonalności)

Poniższa tabela przedstawia aktualny, zweryfikowany stan wszystkich komponentów systemu:

| Obszar / Komponent | Status | Opis obecnego działania |
| --- | --- | --- |
| **Powłoka główna GTK4 / Libadwaita** (`smartlinux/app.py`) | **Działa w pełni** | Główne okno `Smart-Linux`, pasek boczny z kartą urządzenia i listą aktywnych modułów, górna nawigacja, powiadomienia `Adw.ToastOverlay`, dynamiczna zmiana motywów i przeładowanie języka na żywo. |
| **Wiadomości SMS + załączniki MMS** (`modules/sms/`, `modules/mms/`) | **Działa (tryb lokalny / symulacja mostka)** | Lista wątków, wyszukiwanie konwersacji, wysyłanie wiadomości tekstowych z rozwijaniem `:shortcode:`, załączanie wielu plików do 15 MB (walidacja rozmiaru i MIME, podgląd miniaturek obrazów, usuwanie załączników), szybkie przejście do połączenia głosowego. |
| **Połączenia głosowe T9** (`modules/calls/`) | **Działa (tryb lokalny / symulacja mostka)** | Klawiatura numeryczna T9, wybieranie numeru, odbieranie i kończenie/odrzucanie połączeń, stoper czasu trwania rozmowy, historia połączeń sesji z oddzwanianiem oraz przycisk symulacji połączenia przychodzącego. |
| **Kontakty** (`modules/contacts/`) | **Działa (tryb lokalny / symulacja mostka)** | Książka adresowa z wyszukiwaniem po imieniu/nazwisku/numerze, obsługa wielu numerów telefonu (`Gtk.DropDown`), szybkie przekierowanie do Wiadomości lub Połączeń przez `EventBus`. |
| **Moduł Emoji** (`modules/emoji/`) | **Działa w pełni** | Wbudowany selektor emoji (popover w polu czatu), kategorie, wyszukiwanie po nazwie i `:shortcode:`, automatyczne rozwijanie skrótów przed wysyłką oraz trwała historia ostatnio używanych emoji (`~/.config/smartlinux/recent_emojis.json`). |
| **Parowanie kodem QR + szyfrowany magazyn `skeyx`** (`core/qrcode_svg.py`, `core/skeyx.py`, `core/pairing.py`, `modules/pairing/`) | **Działa w pełni (end-to-end)** | Wbudowany bezbiblioteczny koder QR ISO/IEC 18004 → SVG, serwer HTTP parowania, wymiana kluczy `X25519`, derywacja `HKDF-SHA256` powiązana z adresami MAC obu urządzeń, szyfrowany atomowy zapis `AES-256-GCM` + `Argon2id` w katalogu `skeyx` (`0700`/`0600`), wzajemne `PAIR_ACK`, rollback, wbudowany symulator telefonu Ubuntu Touch. |
| **Odzyskiwanie po usunięciu klucza lub reinstalacji OS** (`core/skeyx.py`, `core/pairing.py`) | **Działa w pełni** | Bezpieczne nadpisywanie i usuwanie kluczy (`_secure_unlink`), rotacja `key_generation` przy ponownym parowaniu po świeżej instalacji Ubuntu lub Ubuntu Touch, wykrywanie `PAIR_KEY_UNKNOWN` / `PAIR_KEY_MISMATCH` (`/api/v1/pair/verify`), zdalne rozparowanie (`DELETE /api/v1/pair`), obsługa uszkodzonych plików `.skeyx`. |
| **Sekcja Ustawienia + Motywy + Tryb jasny/ciemny** (`core/settings.py`, `modules/settings/`, `styles/theme.css`) | **Działa w pełni** | Sekcja Ustawienia w głównym oknie: 4 palety kolorystyczne (Brzoskwiniowy, Błękit Ubuntu Touch, Szałwiowy, Grafitowy), tryb Jasny / Ciemny / Systemowy, zarządzanie kluczami `skeyx`, sekcja „O aplikacji” z numerem wersji, trwały zapis w `~/.config/smartlinux/settings.json`. |
| **Wielojęzyczność (Paczki językowe i18n)** (`core/i18n.py`, `locales/*.json`) | **Działa w pełni** | Rozwijana lista **Język Interfejsu** z osobnymi paczkami **Polski (`pl`)**, **English (`en`)**, **Русский (`ru`)**; natychmiastowe tłumaczenie całego interfejsu bez restartu i trwałe zapamiętywanie wyboru. |
| **Połączenie z fizycznym demonem Ubuntu Touch** (`core/bridge.py`) | **W przygotowaniu (warstwa kliencka gotowa)** | Interfejs `UbuntuTouchBridge` i klient `HttpUbuntuTouchBridge` są zaimplementowane z automatycznym fallbackiem na `MockUbuntuTouchBridge`; docelowy demon po stronie Ubuntu Touch (`Smart-Linux Touch`) stanowi kolejny etap projektu. |

---

## 3. Architektura systemu

### 3.1. Diagram architektury

```text
+-------------------------------------------------------------------------+
|                     SmartLinuxApp (Adw.Application)                     |
|                     SmartLinuxWindow (Adw.ApplicationWindow)            |
+-------------------------------------------------------------------------+
        |                         |                          |
        v                         v                          v
+----------------+      +-------------------+      +----------------------+
| ModuleRegistry |<---->|     EventBus      |<---->|      AppContext      |
|  (SmartModule) |      | (Pub/Sub zdarzeń) |      | (DI: bridge, events, |
+----------------+      +-------------------+      |  toast, navigate)    |
        |                                          +----------------------+
        | rejestruje moduły
        +---> SmsModule       (nav: Wiadomości — SMS + załączniki MMS)
        +---> MmsModule       (usługowy: walidacja MIME/15 MB, wysyłka MMS)
        +---> CallsModule     (nav: Połączenia — klawiatura T9, stoper)
        +---> ContactsModule  (nav: Kontakty — książka, wiele numerów)
        +---> EmojiModule     (usługowy: popover emoji, :shortcode:, historia)
        +---> PairingModule   (nav: Parowanie — QR, serwer HTTP, skeyx)
        +---> SettingsModule  (nav: Ustawienia — język, motywy, klucze, wersja)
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

### 3.2. Struktura katalogów repozytorium

```text
SmartLinux/
├── run.py                                  # Szybki punkt uruchomieniowy
├── pyproject.toml                          # Metadane projektu (`smart-linux`) i package-data
├── README.md                               # Dokumentacja startowa
├── docs/
│   ├── TECHNICAL_DOCUMENTATION_PL.md       # Dokumentacja techniczna (PL)
│   └── TECHNICAL_DOCUMENTATION_EN.md       # Dokumentacja techniczna (EN)
├── smartlinux/
│   ├── __init__.py                         # Definicja `__version__ = "0.1.1"`
│   ├── app.py                              # `SmartLinuxApp` i `SmartLinuxWindow`
│   ├── assets/icons/hicolor/scalable/actions/
│   │   ├── smartlinux-emoji-symbolic.svg   # Własna ikona SVG wyboru emoji
│   │   └── smartlinux-paperclip-symbolic.svg # Własna ikona SVG załącznika
│   ├── core/
│   │   ├── bridge.py                       # Abstrakcja `UbuntuTouchBridge`, Mock + HTTP stub
│   │   ├── i18n.py                         # `LanguageManager` i globalna funkcja `t()`
│   │   ├── icons.py                        # Rejestracja ikon SVG i tekstury Gdk.Texture
│   │   ├── models.py                       # Wspólne modele danych (dataclasses)
│   │   ├── module_base.py                  # Kontrakt bazowy `SmartModule`
│   │   ├── pairing.py                      # Protokół QR, `DesktopPairingServer`, `PhonePairingClient`
│   │   ├── qrcode_svg.py                   # Czysto-pythonowy koder QR ISO/IEC 18004 → SVG
│   │   ├── registry.py                     # `ModuleRegistry`, `EventBus`, `AppContext`
│   │   ├── settings.py                     # `SettingsStore`, `AppSettings`, definicje 4 motywów
│   │   └── skeyx.py                        # Kryptografia MAC-HKDF i szyfrowany magazyn `skeyx`
│   ├── locales/
│   │   ├── pl.json                         # Paczka językowa: Polski
│   │   ├── en.json                         # Paczka językowa: English
│   │   └── ru.json                         # Paczka językowa: Русский
│   ├── modules/
│   │   ├── calls/                          # Moduł Połączenia (`module.py`, `service.py`)
│   │   ├── contacts/                       # Moduł Kontakty (`module.py`, `service.py`)
│   │   ├── emoji/                          # Moduł Emoji (`catalog.py`, `module.py`, `service.py`)
│   │   ├── mms/                            # Usługa MMS (`module.py`, `service.py`)
│   │   ├── pairing/                        # Moduł Parowanie (`module.py`, `settings_dialog.py`)
│   │   ├── settings/                       # Moduł Ustawienia (`module.py`)
│   │   └── sms/                            # Moduł Wiadomości (`module.py`, `service.py`)
│   └── styles/
│       └── theme.css                       # Style GTK4 dla 4 motywów (jasny + ciemny)
└── tests/
    ├── test_i18n.py                        # Testy paczek językowych i parytetu kluczy
    ├── test_pairing_skeyx.py               # Testy kryptografii, parowania QR i odzyskiwania OS
    └── test_settings.py                    # Testy trwałości ustawień i motywów
```

### 3.3. Kontrakt modułu i komunikacja (`EventBus`)

Każdy moduł dziedziczy po `SmartModule` (`smartlinux/core/module_base.py`) i implementuje cykl życia:
- `on_initialize()` — rejestracja subskrypcji w `EventBus` (wywoływana raz na start aplikacji).
- `build_view()` — budowa drzewa widgetów GTK4 (wywoływana na starcie oraz podczas zmiany języka na żywo — stan biznesowy modułu jest przechowywany w serwisach, dzięki czemu nie ginie przy przebudowie UI).
- `get_title()` — dynamiczny tytuł modułu w aktywnym języku (`t("nav.*")`).
- `on_activated()` — odświeżenie widoku po przełączeniu zakładki.
- `on_shutdown()` — sprzątanie zasobów (zatrzymanie timera połączenia, serwera HTTP parowania itd.).

Zdarzenia publikowane w `EventBus`:
- `sms.open_recipient(phone_number, contact_name)` — otwarcie czatu z wybranym kontaktem.
- `calls.dial_number(phone_number, contact_name)` — rozpoczęcie połączenia z innego modułu.
- `calls.incoming(phone_number, contact_name)` — przychodzące połączenie.
- `device.paired(record)` / `device.unpaired(pair_id)` — aktualizacja karty urządzenia w pasku bocznym i listy kluczy w Ustawieniach.
- `appearance.changed(settings)` — natychmiastowa zmiana motywu kolorystycznego i schematu jasny/ciemny/systemowy.
- `language.changed(language)` — przeładowanie interfejsu w nowym języku bez restartu.

---

## 4. Szczegółowy opis kluczowych podsystemów

### 4.1. Kryptografia, parowanie QR i magazyn `skeyx`

Podsystem parowania (`smartlinux/core/qrcode_svg.py`, `smartlinux/core/skeyx.py`, `smartlinux/core/pairing.py`) realizuje kompletny, odporny na podsłuch i przeinstalowanie systemu przepływ:

1. **Generowanie kodu QR (`qrcode_svg.py`):**
   - Własna implementacja standardu **ISO/IEC 18004** w czystym Pythonie (tryb bajtowy UTF-8, wersje 1–16, poziomy korekcji błędów `L` i `M`, arytmetyka Reed-Solomon w `GF(256)`, dobór optymalnej maski 0–7, bity formatu i wersji).
   - Renderuje wektorowy `<svg>` ładowany bezpośrednio do `Gdk.Texture.new_from_bytes(...)` bez żadnych zewnętrznych zależności.
2. **Zawartość kodu QR (`QrPairingPayload`):**
   - Kompaktowy JSON zawierający: wersję protokołu (`v: 1`), jednorazowe `session_id`, nazwę PC, adres IP i port serwera parowania, sprzętowy adres MAC komputera (`detect_local_mac()`), tymczasowy klucz publiczny **ECDH X25519**, losowy 256-bitowy `qr_nonce` oraz czas wygaśnięcia (`TTL = 120 s`).
3. **Derywacja kluczy powiązanych z adresami MAC (`derive_pair_keys`):**
   - Oba urządzenia normalizują i sortują oba adresy MAC: `mac_pair = sort(mac_pc, mac_phone) -> "MAC1|MAC2"`.
   - Sól: `salt = SHA-256("SmartLinux-MAC-BIND|" + mac_pair)`.
   - Materiał wejściowy: `ikm = X25519_shared_secret || qr_nonce`.
   - Poprzez **HKDF-SHA256** wyprowadzane są trzy niezależne klucze 256-bitowe:
     - `master_key` (`info = "SmartLinux-skeyx-v1"`),
     - `auth_key` (`info = "SmartLinux-auth-v1"` — podpisy HMAC-SHA256 dla API i `PAIR_ACK`),
     - `enc_key` (`info = "SmartLinux-enc-v1"` — szyfrowanie ładunków),
     - `pair_id = SHA-256(mac_pair)[:16]`.
4. **Szyfrowany magazyn `skeyx` (`SkeyxStore`):**
   - Ścieżka PC: `~/.config/smartlinux/skeyx/` (uprawnienia katalogu `0700`, plików `0600`).
   - Ścieżka telefonu (Ubuntu Touch / symulator): `~/.local/share/smartlinux.ihusky02/skeyx/`.
   - Format pliku `pair_<pair_id>.skeyx` (`schema: "smartlinux.skeyx.v1"`):
     - Szyfrowanie **AES-256-GCM** z uwierzytelnionymi danymi dodatkowymi (`AAD = schema|pair_id|mac_pair_hash`).
     - Klucz szyfrujący plik (KEK) wyprowadzany przez **Argon2id** (`64 MiB`, per-plik losowy `salt` 16 B) z lokalnego sekretu urządzenia (`.device_vault.seed` + `/etc/machine-id`), z fallbackiem na `Scrypt`.
     - Zapis jest **atomowy** (`.tmp` → `fsync` → `chmod 600` → `os.replace`), a usuwanie nadpisuje plik losowymi bajtami przed wywołaniem `unlink` (`_secure_unlink`).
5. **Obsługa usuwania klucza i świeżej reinstalacji systemu (PC lub Telefon):**
   - Każda para posiada licznik generacji **`key_generation`**.
   - Ponowne zeskanowanie świeżego kodu QR po reinstalacji Ubuntu (PC) lub Ubuntu Touch (telefon) wykonuje bezpieczną rotację klucza (`key_generation = max(pc_gen, phone_gen) + 1`) i unieważnia stary klucz.
   - W trakcie rotacji stary rekord jest zachowywany w pamięci — jeśli telefon przerwie proces przed `PAIR_ACK` lub wyśle `/rollback`, poprzedni działający klucz zostaje przywrócony.
   - Nieczytelne pliki `.skeyx` (np. przeniesione z kopii zapasowej na nowy system ze zmienionym `/etc/machine-id`) są wykrywane przez `list_corrupted_files()` i bezpiecznie nadpisywane przy ponownym parowaniu lub czyszczeniu w Ustawieniach.

### 4.2. Endpointy HTTP zaimplementowane w serwerze parowania (`DesktopPairingServer`)

| Metoda | Endpoint | Autoryzacja | Opis |
| --- | --- | --- | --- |
| `POST` | `/api/v1/pair/complete` | `nonce_proof` (HMAC z `qr_nonce`) | Weryfikuje TTL, jednorazowość sesji, wykonuje X25519 + HKDF-MAC, zapisuje `pair_<id>.skeyx` (stan `pending_ack`) i zwraca `pc_ack_hmac` oraz `key_generation`. |
| `POST` | `/api/v1/pair/ack` | `phone_ack_hmac` | Weryfikuje potwierdzenie zapisu po stronie telefonu i oznacza rekord jako `confirmed = True`. |
| `POST` | `/api/v1/pair/rollback` | `pair_id` | Wycofuje niedokończone parowanie (przywraca poprzedni klucz w razie rotacji lub usuwa plik tymczasowy). |
| `POST` | `/api/v1/pair/verify` | Nagłówki HMAC (`X-SmartLinux-*`) | Weryfikuje zgodność klucza z oknem czasowym ±30 s; zwraca `verified` lub `401` z kodem `PAIR_KEY_UNKNOWN`, `PAIR_KEY_MISMATCH` lub `PAIR_KEY_CORRUPTED` i flagą `repair_required: true`. |
| `DELETE` | `/api/v1/pair` | Nagłówki HMAC (`X-SmartLinux-*`) | Zdalne rozparowanie zainicjowane z Ustawień partnera — bezpiecznie usuwa plik `.skeyx` i generuje nowy kod QR. |

Nagłówki uwierzytelniające dla wywołań po sparowaniu:
- `X-SmartLinux-Pair-Id`
- `X-SmartLinux-Timestamp` (UTC Unix timestamp, akceptowany rozjazd ±30 s)
- `X-SmartLinux-Nonce`
- `X-SmartLinux-Signature`: `HMAC-SHA256(auth_key, METHOD|PATH|TIMESTAMP|NONCE|SHA256(BODY))`

### 4.3. System ustawień, motywów i paczek językowych (`i18n`)

- **Plik ustawień użytkownika:** `~/.config/smartlinux/settings.json` (`theme`, `color_scheme`, `language`).
- **Dostępne motywy CSS (`smartlinux/styles/theme.css`):**
  - `peach` (Brzoskwiniowy — domyślny),
  - `ocean` (Błękit Ubuntu Touch),
  - `sage` (Szałwiowy),
  - `slate` (Grafitowy).
  Każdy motyw posiada pełną definicję jasną oraz ciemną (`.dark-mode`) oraz współpracuje z `Adw.StyleManager` (`FORCE_LIGHT`, `FORCE_DARK`, `DEFAULT` z reakcją na sygnał `notify::dark`).
- **Paczki językowe (`smartlinux/locales/*.json`):**
  - Obecnie dostępne: `pl.json` (Polski), `en.json` (English), `ru.json` (Русский) — ponad 135 kluczy tłumaczeń w każdej paczce, ze 100% parytetem weryfikowanym testami automatycznymi.
  - **Dodanie nowego języka:** wystarczy utworzyć nowy plik `smartlinux/locales/<kod>.json` o identycznej strukturze (`code`, `name`, `native_name`, `strings`). `LanguageManager` automatycznie wykryje go przy starcie i doda do rozwijanej listy **Język Interfejsu**.

---

## 5. Przechowywane pliki lokalne (runtime)

| Ścieżka | Zawartość | Uprawnienia |
| --- | --- | --- |
| `~/.config/smartlinux/settings.json` | Wybrany motyw, tryb jasny/ciemny/systemowy oraz język interfejsu | Domyślne użytkownika |
| `~/.config/smartlinux/recent_emojis.json` | Historia do 12 ostatnio używanych emoji | Domyślne użytkownika |
| `~/.config/smartlinux/skeyx/` | Zaszyfrowane pliki kluczy sparowanych urządzeń (`pair_<id>.skeyx`) i `.device_vault.seed` | Katalog `0700`, pliki `0600` |
| `~/.local/share/smartlinux.ihusky02/skeyx/` | Symulowany magazyn kluczy telefonu (tworzony przez przycisk *Symuluj telefon UT*) | Katalog `0700`, pliki `0600` |

---

## 6. Wymagania, uruchomienie i testy automatyczne

### 6.1. Zależności systemowe (Ubuntu)

```bash
sudo apt install -y python3-gi python3-gi-cairo python3-cryptography gir1.2-gtk-4.0 gir1.2-adw-1
```

### 6.2. Uruchomienie aplikacji

```bash
cd /home/user/desktop/SmartLinux
python3 run.py
```

### 6.3. Testy automatyczne

Zestaw 16 testów jednostkowych i integracyjnych (`unittest`):

```bash
python3 -W default -m unittest discover -s tests -v
```

Zakres testów:
- `tests/test_pairing_skeyx.py` (9 testów): normalizacja i niezależność kolejności adresów MAC, derywacja HKDF-MAC, poprawność macierzy/SVG kodu QR, pełny handshake end-to-end z podwójnym zaszyfrowanym `skeyx`, weryfikacja uprawnień `0700`/`0600`, odrzucanie wygasłych i ponownych kodów QR, odzyskiwanie po świeżej instalacji systemu na PC i na telefonie, obsługa nieczytelnych plików `.skeyx`, zdalne rozparowanie `DELETE /api/v1/pair`, blokada `allow_repair=False`.
- `tests/test_settings.py` (4 testy): wartości domyślne, zapis/odczyt motywu i trybu ciemnego, normalizacja błędnych wartości, unikalność definicji motywów.
- `tests/test_i18n.py` (3 testy): ładowanie i dokładny parytet kluczy między `pl.json`, `en.json` i `ru.json`, weryfikacja że każdy klucz `t("...")` użyty w kodzie źródłowym istnieje we wszystkich paczkach, przełączanie języka w locie i zapisywanie wyboru w `settings.json`.
