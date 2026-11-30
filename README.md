# Smart-Linux

Modułowa aplikacja desktopowa dla Ubuntu (Python 3 + GTK4 + Libadwaita) przygotowana do integracji ze smartfonem z systemem **Ubuntu Touch** (Lomiri / `oFono` / `nuntium`).

## Architektura modułowa

Każda funkcja jest osobnym, niezależnym modułem implementującym kontrakt `SmartModule` (`smartlinux/core/module_base.py`) i komunikującym się z pozostałymi poprzez `EventBus` oraz `ModuleRegistry`:

- `smartlinux/core/` — rdzeń aplikacji (`SmartModule`, `ModuleRegistry`, `EventBus`, wspólne modele, ikony SVG oraz warstwa transportu `UbuntuTouchBridge` z trybem symulacji `MockUbuntuTouchBridge` i przygotowanym klientem `HttpUbuntuTouchBridge`).
- `smartlinux/modules/sms/` — moduł **Wiadomości** (wątki SMS/MMS, wysyłanie tekstu i załączników do 15 MB przez ikonę agrafki, wbudowany selektor emoji w polu tekstowym, wyszukiwanie i integracja z Kontaktami).
- `smartlinux/modules/mms/` — moduł usługowy **MMS** (walidacja załączników do 15 MB, detekcja MIME i wysyłka przez mostek `nuntium`, zintegrowany bezpośrednio z oknem czatu).
- `smartlinux/modules/calls/` — moduł **Połączenia** (klawiatura numeryczna T9, wykonywanie i odbieranie połączeń, stoper aktywnego połączenia, symulator połączeń przychodzących).
- `smartlinux/modules/contacts/` — moduł **Kontakty** (książka adresowa, obsługa wielu numerów, szybkie przekierowanie do Wiadomości lub Połączenia).
- `smartlinux/modules/emoji/` — moduł usługowy **Emoji** (katalog z kategoriami, wyszukiwanie, skróty `:shortcode:`, historia ostatnio używanych oraz okienko wyboru emoji pod ikoną buźki w czacie).

## Wymagania i uruchomienie (Ubuntu)

```bash
sudo apt install -y python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
cd /home/user/desktop/SmartLinux
python3 run.py
```
