"""Unit tests verifying custom SVG icon markup and 60s battery polling helpers."""

from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET

from smartlinux.app import SmartLinuxWindow
from smartlinux.core import icons
from smartlinux.core.i18n import set_language


class IconsAndBatteryTests(unittest.TestCase):
    def test_all_custom_svg_icons_are_valid_xml(self) -> None:
        svg_constants = [
            icons._MESSAGE_BUBBLE_CIRCLE_SVG,
            icons._MESSAGE_BUBBLE_GLYPH_SVG,
            icons._CALLS_CIRCLE_SVG,
            icons._NOTIFICATIONS_CIRCLE_SVG,
            icons._CONTACTS_CIRCLE_SVG,
            icons._PAIRING_CIRCLE_SVG,
            icons._SETTINGS_CIRCLE_SVG,
            icons._LINUX_PHONE_SVG,
        ]
        for svg in svg_constants:
            root = ET.fromstring(svg)
            self.assertTrue(root.tag.endswith("svg"))
            self.assertIn("viewBox", root.attrib)

    def test_battery_polling_interval_and_label_formatting(self) -> None:
        self.assertEqual(SmartLinuxWindow.BATTERY_POLL_INTERVAL_SECONDS, 60)
        set_language("pl")
        normal = SmartLinuxWindow._format_battery_label(68, False)
        charging = SmartLinuxWindow._format_battery_label(92, True)
        clamped = SmartLinuxWindow._format_battery_label(140, False)

        self.assertIn("68%", normal)
        self.assertIn("🔋", normal)
        self.assertIn("92%", charging)
        self.assertIn("⚡", charging)
        self.assertIn("100%", clamped)


if __name__ == "__main__":
    unittest.main()
