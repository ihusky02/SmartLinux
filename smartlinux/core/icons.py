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


def create_message_bubble_circle_image(size: int = 24) -> Gtk.Image:
    """Returns a crisp Gtk.Image showing a message bubble on a circular light-blue background."""
    img = Gtk.Image.new_from_paintable(_get_svg_texture("msg_circle", _MESSAGE_BUBBLE_CIRCLE_SVG))
    img.set_pixel_size(size)
    return img


def create_message_bubble_glyph_image(size: int = 22) -> Gtk.Image:
    """Returns a crisp white message bubble Gtk.Image suitable for a round light-blue button."""
    img = Gtk.Image.new_from_paintable(_get_svg_texture("msg_glyph", _MESSAGE_BUBBLE_GLYPH_SVG))
    img.set_pixel_size(size)
    return img
