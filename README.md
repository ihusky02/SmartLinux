# SmartLinux

Modułowa aplikacja desktopowa dla Ubuntu (Python 3 + GTK4 + Libadwaita) przygotowana do integracji ze smartfonem z systemem **Ubuntu Touch** (Lomiri / `oFono` / `nuntium`).

## Architektura modułowa

Każda funkcja jest osobnym, niezależnym modułem implementującym kontrakt `SmartModule` (`smartlinux/core/module_base.py`) i komunikującym się z pozostałymi poprzez `EventBus` oraz `ModuleRegistry`:

- `smartlinux/core/` — rdzeń aplikacji (`SmartModule`, `ModuleRegistry`, `EventBus`, wspólne modele oraz warstwa transportu `UbuntuTouchBridge` z trybem symulacji `MockUbuntuTouchBridge` i przygotowanym klientem `HttpUbuntuTouchBridge`).
- `smartlinux/modules/sms/` — moduł **Wiadomości SMS** (wątki, wysyłanie, wyszukiwanie, integracja z Emoji i Kontaktami).
- `smartlinux/modules/mms/` — moduł **Wiadomości MMS** (kompozytor MMS, wybór załączników z podglądem zdjęć, historia MMS, integracja z Emoji).
- `smartlinux/modules/calls/` — moduł **Połączenia** (klawiatura numeryczna T9, wykonywanie i odbieranie połączeń, stoper aktywnego połączenia, symulator połączeń przychodzących).
- `smartlinux/modules/contacts/` — moduł **Kontakty** (książka adresowa, obsługa wielu numerów, szybkie przekierowanie do SMS, MMS lub Połączenia).
- `smartlinux/modules/emoji/` — moduł **Emoji** (katalog z kategoriami, wyszukiwanie, skróty `:shortcode:`, historia ostatnio używanych oraz reużywalny popover osadzany w SMS i MMS).

## Wymagania i uruchomienie (Ubuntu)

```bash
sudo apt install -y python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
cd /home/surface/desktop/SmartLinux
python3 run.py
```
