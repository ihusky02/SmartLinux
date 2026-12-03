"""Custom vector icon registry and helpers for SmartLinux GTK4 UI."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk

ICONS_DIR = Path(__file__).resolve().parent.parent / "assets" / "icons"

# Crisp message bubble on a round light-blue background
_MESSAGE_BUBBLE_CIRCLE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="slMsgBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#8BD5FF"/>
      <stop offset="100%" stop-color="#4AAEF8"/>
    </linearGradient>
  </defs>
  <circle cx="32" cy="32" r="30" fill="url(#slMsgBg)"/>
  <path d="M32 17C22.6 17 15 23.1 15 30.7C15 34.9 17.3 38.6 21 41.1L19.1 47.4C18.9 48.1 19.6 48.7 20.3 48.4L27.5 44.8C28.9 45.1 30.4 45.3 32 45.3C41.4 45.3 49 39.2 49 31.6C49 23.1 41.4 17 32 17Z" fill="#FFFFFF"/>
  <rect x="23" y="27.2" width="18" height="3" rx="1.5" fill="#5CB8FA"/>
  <rect x="23" y="33.2" width="12" height="3" rx="1.5" fill="#8FD6FF"/>
</svg>"""

# Standalone crisp white message bubble glyph (for placement inside round light-blue buttons)
_MESSAGE_BUBBLE_GLYPH_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <path d="M32 11C19.3 11 9 19.4 9 29.8C9 35.6 12.2 40.7 17.2 44.1L14.5 52.8C14.2 53.7 15.2 54.5 16.1 54.1L25.9 49.2C27.9 49.6 29.9 49.9 32 49.9C44.7 49.9 55 41.5 55 31.1C55 19.4 44.7 11 32 11Z" fill="#FFFFFF"/>
  <rect x="20" y="25" width="24" height="3.8" rx="1.9" fill="#52B2F9"/>
  <rect x="20" y="32.8" width="16" height="3.8" rx="1.9" fill="#87D2FF"/>
</svg>"""

# Voice Calls icon: emerald green circular badge with white handset and sound waves
_CALLS_CIRCLE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="slCallBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#5CE07E"/>
      <stop offset="100%" stop-color="#16A34A"/>
    </linearGradient>
  </defs>
  <circle cx="32" cy="32" r="30" fill="url(#slCallBg)"/>
  <path d="M23.5 17.5C22.4 17.5 21.4 18.1 20.8 19L18.4 22.3C17.3 23.9 17.2 26.0 18.1 27.8C21.0 33.7 25.3 38.8 31.1 42.6C33.8 44.4 36.8 45.7 39.8 46.5C41.8 47.0 43.9 46.4 45.2 44.9L47.7 42.0C48.7 40.8 48.6 39.0 47.4 38.0L42.5 34.1C41.4 33.2 39.8 33.3 38.8 34.3L36.7 36.4C36.2 36.9 35.4 37.0 34.8 36.7C31.7 35.0 29.0 32.3 27.3 29.2C27.0 28.6 27.1 27.8 27.6 27.3L29.7 25.2C30.7 24.2 30.8 22.6 29.9 21.5L26.0 18.6C25.3 17.9 24.4 17.5 23.5 17.5Z" fill="#FFFFFF"/>
  <path d="M36 20.5C40.1 21.3 43.2 24.4 44.0 28.5" fill="none" stroke="#FFFFFF" stroke-width="3" stroke-linecap="round" opacity="0.88"/>
  <path d="M36.5 25.5C38.2 26.0 39.5 27.3 40.0 29.0" fill="none" stroke="#FFFFFF" stroke-width="3" stroke-linecap="round" opacity="0.88"/>
</svg>"""

# Notifications icon: warm amber-orange circular badge with white bell and coral alert dot
_NOTIFICATIONS_CIRCLE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="slNotifBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#FCD34D"/>
      <stop offset="100%" stop-color="#EA580C"/>
    </linearGradient>
  </defs>
  <circle cx="32" cy="32" r="30" fill="url(#slNotifBg)"/>
  <path d="M32 15.5C30.6 15.5 29.5 16.6 29.5 18V19.3C24.2 20.4 20.5 24.9 20.5 30.4V37.2L17.6 40.6C16.9 41.4 17.5 42.7 18.6 42.7H45.4C46.5 42.7 47.1 41.4 46.4 40.6L43.5 37.2V30.4C43.5 24.9 39.8 20.4 34.5 19.3V18C34.5 16.6 33.4 15.5 32 15.5Z" fill="#FFFFFF"/>
  <path d="M27.6 45C28.2 47.3 30.0 49 32 49C34.0 49 35.8 47.3 36.4 45H27.6Z" fill="#FFFFFF"/>
  <circle cx="44" cy="21" r="6" fill="#EF4444" stroke="#FFFFFF" stroke-width="2.2"/>
</svg>"""

# Contacts icon: indigo-violet circular badge with crisp dual contact silhouettes
_CONTACTS_CIRCLE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="slContBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#A78BFA"/>
      <stop offset="100%" stop-color="#4F46E5"/>
    </linearGradient>
  </defs>
  <circle cx="32" cy="32" r="30" fill="url(#slContBg)"/>
  <circle cx="42.5" cy="25.5" r="5.5" fill="#FFFFFF" opacity="0.65"/>
  <path d="M36 44.5C36.6 39.8 40.0 36.8 44.4 36.8C47.7 36.8 50.4 38.6 51.6 41.5C52.1 42.8 51.1 44.5 49.6 44.5H36Z" fill="#FFFFFF" opacity="0.65"/>
  <circle cx="27.5" cy="24" r="7.5" fill="#FFFFFF"/>
  <path d="M14.5 45.5C15.1 38.6 20.6 34.2 27.5 34.2C34.4 34.2 39.9 38.6 40.5 45.5C40.6 46.8 39.6 48 38.2 48H16.8C15.4 48 14.4 46.8 14.5 45.5Z" fill="#FFFFFF"/>
</svg>"""

# Pairing icon: teal circular badge with crisp QR code motif
_PAIRING_CIRCLE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="slPairBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#2DD4BF"/>
      <stop offset="100%" stop-color="#0F766E"/>
    </linearGradient>
  </defs>
  <circle cx="32" cy="32" r="30" fill="url(#slPairBg)"/>
  <rect x="17" y="17" width="12.5" height="12.5" rx="2.5" fill="none" stroke="#FFFFFF" stroke-width="3.2"/>
  <rect x="21.2" y="21.2" width="4.1" height="4.1" rx="1" fill="#FFFFFF"/>
  <rect x="34.5" y="17" width="12.5" height="12.5" rx="2.5" fill="none" stroke="#FFFFFF" stroke-width="3.2"/>
  <rect x="38.7" y="21.2" width="4.1" height="4.1" rx="1" fill="#FFFFFF"/>
  <rect x="17" y="34.5" width="12.5" height="12.5" rx="2.5" fill="none" stroke="#FFFFFF" stroke-width="3.2"/>
  <rect x="21.2" y="38.7" width="4.1" height="4.1" rx="1" fill="#FFFFFF"/>
  <rect x="34.5" y="34.5" width="5.2" height="5.2" rx="1.2" fill="#FFFFFF"/>
  <rect x="42.2" y="34.5" width="5.2" height="5.2" rx="1.2" fill="#FFFFFF"/>
  <rect x="34.5" y="42.2" width="5.2" height="5.2" rx="1.2" fill="#FFFFFF"/>
  <rect x="42.2" y="42.2" width="5.2" height="5.2" rx="1.2" fill="#FFFFFF" opacity="0.72"/>
</svg>"""

# Settings icon: cool slate-steel circular badge with crisp gear wheel
_SETTINGS_CIRCLE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="slSetBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#94A3B8"/>
      <stop offset="100%" stop-color="#475569"/>
    </linearGradient>
  </defs>
  <circle cx="32" cy="32" r="30" fill="url(#slSetBg)"/>
  <g fill="#FFFFFF">
    <rect x="29" y="14.5" width="6" height="8" rx="2.2"/>
    <rect x="29" y="41.5" width="6" height="8" rx="2.2"/>
    <rect x="14.5" y="29" width="8" height="6" rx="2.2"/>
    <rect x="41.5" y="29" width="8" height="6" rx="2.2"/>
    <rect x="29" y="14.5" width="6" height="8" rx="2.2" transform="rotate(45 32 32)"/>
    <rect x="29" y="41.5" width="6" height="8" rx="2.2" transform="rotate(45 32 32)"/>
    <rect x="14.5" y="29" width="8" height="6" rx="2.2" transform="rotate(45 32 32)"/>
    <rect x="41.5" y="29" width="8" height="6" rx="2.2" transform="rotate(45 32 32)"/>
    <circle cx="32" cy="32" r="12.5"/>
  </g>
  <circle cx="32" cy="32" r="6" fill="url(#slSetBg)"/>
</svg>"""

# Smartphone with Linux Tux penguin emblem on screen (for the sidebar device card)
_LINUX_PHONE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96" viewBox="0 0 96 96">
  <defs>
    <linearGradient id="slPhoneBody" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#374151"/>
      <stop offset="100%" stop-color="#111827"/>
    </linearGradient>
    <linearGradient id="slPhoneScreen" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#38BDF8"/>
      <stop offset="52%" stop-color="#2563EB"/>
      <stop offset="100%" stop-color="#1E1B4B"/>
    </linearGradient>
    <linearGradient id="slTuxBeak" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#FBBF24"/>
      <stop offset="100%" stop-color="#EA580C"/>
    </linearGradient>
  </defs>
  <!-- Side hardware buttons -->
  <rect x="74" y="27" width="3" height="10" rx="1.5" fill="#4B5563"/>
  <rect x="74" y="41" width="3" height="15" rx="1.5" fill="#4B5563"/>
  <!-- Smartphone chassis -->
  <rect x="20" y="6" width="54" height="84" rx="11" fill="url(#slPhoneBody)" stroke="#6B7280" stroke-width="1.6"/>
  <!-- Screen -->
  <rect x="24.5" y="14.5" width="45" height="67" rx="6" fill="url(#slPhoneScreen)"/>
  <!-- Subtle diagonal glass reflection -->
  <path d="M24.5 20.5C24.5 17.2 27.2 14.5 30.5 14.5H51L24.5 48V20.5Z" fill="#FFFFFF" opacity="0.11"/>
  <!-- Top speaker & camera dot -->
  <rect x="39" y="9.5" width="14" height="2.4" rx="1.2" fill="#6B7280"/>
  <circle cx="57" cy="10.7" r="1.4" fill="#60A5FA"/>
  <!-- Bottom gesture pill -->
  <rect x="39" y="84.5" width="16" height="2.4" rx="1.2" fill="#9CA3AF"/>
  <!-- Soft halo behind Linux Tux -->
  <circle cx="47" cy="48" r="19" fill="#FFFFFF" opacity="0.14"/>
  <!-- Linux Tux Penguin -->
  <!-- Flippers -->
  <ellipse cx="34.5" cy="51.5" rx="4.2" ry="9.5" transform="rotate(18 34.5 51.5)" fill="#111827"/>
  <ellipse cx="59.5" cy="51.5" rx="4.2" ry="9.5" transform="rotate(-18 59.5 51.5)" fill="#111827"/>
  <!-- Main body & head -->
  <ellipse cx="47" cy="52.5" rx="12.5" ry="15" fill="#111827"/>
  <circle cx="47" cy="36.5" r="9.5" fill="#111827"/>
  <!-- White belly -->
  <ellipse cx="47" cy="54.2" rx="8.6" ry="11.4" fill="#F9FAFB"/>
  <!-- Eyes -->
  <ellipse cx="43.6" cy="35.3" rx="2.4" ry="3.1" fill="#FFFFFF"/>
  <ellipse cx="50.4" cy="35.3" rx="2.4" ry="3.1" fill="#FFFFFF"/>
  <circle cx="44.2" cy="35.6" r="1.25" fill="#111827"/>
  <circle cx="49.8" cy="35.6" r="1.25" fill="#111827"/>
  <circle cx="44.6" cy="34.9" r="0.45" fill="#FFFFFF"/>
  <circle cx="50.2" cy="34.9" r="0.45" fill="#FFFFFF"/>
  <!-- Orange beak -->
  <path d="M43.2 39.2C45.3 37.9 48.7 37.9 50.8 39.2C51.4 39.6 51.2 40.7 50.3 41.2L47 43.2L43.7 41.2C42.8 40.7 42.6 39.6 43.2 39.2Z" fill="url(#slTuxBeak)"/>
  <!-- Orange feet -->
  <ellipse cx="40.5" cy="66.5" rx="5.2" ry="2.7" transform="rotate(-10 40.5 66.5)" fill="url(#slTuxBeak)"/>
  <ellipse cx="53.5" cy="66.5" rx="5.2" ry="2.7" transform="rotate(10 53.5 66.5)" fill="url(#slTuxBeak)"/>
</svg>"""

_TEXTURE_CACHE: dict[str, Gdk.Texture] = {}


def register_app_icons(display: Optional[Gdk.Display] = None) -> None:
    """Registers bundled SmartLinux symbolic icons on the active GTK4 IconTheme."""
    disp = display or Gdk.Display.get_default()
    if disp is None or not ICONS_DIR.exists():
        return
    theme = Gtk.IconTheme.get_for_display(disp)
    path_str = str(ICONS_DIR)
    if path_str not in theme.get_search_path():
        theme.add_search_path(path_str)


def _get_svg_texture(cache_key: str, svg_markup: str) -> Gdk.Texture:
    texture = _TEXTURE_CACHE.get(cache_key)
    if texture is None:
        texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(svg_markup.encode("utf-8")))
        _TEXTURE_CACHE[cache_key] = texture
    return texture


def _make_svg_image(cache_key: str, svg_markup: str, size: int) -> Gtk.Image:
    img = Gtk.Image.new_from_paintable(_get_svg_texture(cache_key, svg_markup))
    img.set_pixel_size(size)
    return img


def create_message_bubble_circle_image(size: int = 24) -> Gtk.Image:
    """Returns a crisp Gtk.Image showing a message bubble on a circular light-blue background."""
    return _make_svg_image("msg_circle", _MESSAGE_BUBBLE_CIRCLE_SVG, size)


def create_message_bubble_glyph_image(size: int = 22) -> Gtk.Image:
    """Returns a crisp white message bubble Gtk.Image suitable for a round light-blue button."""
    return _make_svg_image("msg_glyph", _MESSAGE_BUBBLE_GLYPH_SVG, size)


def create_calls_circle_image(size: int = 24) -> Gtk.Image:
    """Returns a crisp circular emerald-green Voice Calls icon."""
    return _make_svg_image("calls_circle", _CALLS_CIRCLE_SVG, size)


def create_notifications_circle_image(size: int = 24) -> Gtk.Image:
    """Returns a crisp circular amber-orange Notifications icon."""
    return _make_svg_image("notifications_circle", _NOTIFICATIONS_CIRCLE_SVG, size)


def create_contacts_circle_image(size: int = 24) -> Gtk.Image:
    """Returns a crisp circular indigo-violet Contacts icon."""
    return _make_svg_image("contacts_circle", _CONTACTS_CIRCLE_SVG, size)


def create_pairing_circle_image(size: int = 24) -> Gtk.Image:
    """Returns a crisp circular teal QR Pairing icon."""
    return _make_svg_image("pairing_circle", _PAIRING_CIRCLE_SVG, size)


def create_settings_circle_image(size: int = 24) -> Gtk.Image:
    """Returns a crisp circular steel-slate Settings icon."""
    return _make_svg_image("settings_circle", _SETTINGS_CIRCLE_SVG, size)


def create_linux_phone_image(size: int = 62) -> Gtk.Image:
    """Returns a crisp Gtk.Image of a smartphone displaying the Linux Tux penguin emblem."""
    return _make_svg_image("linux_phone", _LINUX_PHONE_SVG, size)
