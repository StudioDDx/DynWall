#!/usr/bin/env python3
"""Unit tests for dynwall's pure functions.

Run: python3 test_dynwall.py
"""

import json
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from PIL import ImageChops, ImageStat
import importlib.util
from importlib.machinery import SourceFileLoader

_spec = importlib.util.spec_from_loader("dynwall", SourceFileLoader("dynwall", str(Path(__file__).parent / "dynwall")))
dynwall = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dynwall)


class TestHelpers(unittest.TestCase):
    def test_hex_rgb(self):
        self.assertEqual(dynwall.hex_rgb("#ff0080"), (255, 0, 128))
        self.assertEqual(dynwall.hex_rgb("00ff00"), (0, 255, 0))

    def test_hex_rgb_tolerates_bad_colors(self):
        fb = (136, 136, 136)
        self.assertEqual(dynwall.hex_rgb("red"), fb)
        self.assertEqual(dynwall.hex_rgb("#ff00"), fb)
        self.assertEqual(dynwall.hex_rgb(None), fb)
        self.assertEqual(dynwall.hex_rgb("#zzzzzz"), fb)

    def test_num_parses_ranges(self):
        self.assertEqual(dynwall.num(0.5, 0), 0.5)
        self.assertEqual(dynwall.num("0.06-0.12", 0), 0.09)
        self.assertEqual(dynwall.num("junk", 1.5), 1.5)
        self.assertEqual(dynwall.num(None, 2.0), 2.0)

    def test_clamp(self):
        self.assertEqual(dynwall.clamp(5, 0, 10), 5)
        self.assertEqual(dynwall.clamp(-1, 0, 10), 0)
        self.assertEqual(dynwall.clamp(99, 0, 10), 10)

    def test_fallback_spec_valid(self):
        spec = dynwall.fallback_spec(datetime(2026, 1, 1, 12, 0), "sunny")
        self.assertGreaterEqual(len(spec["gradient"]), 2)
        for c in spec["gradient"]:
            dynwall.hex_rgb(c)  # must parse
        night = dynwall.fallback_spec(datetime(2026, 1, 1, 2, 0), "clear")
        self.assertGreater(night["stars"], 0)

    def test_load_config_clamps(self):
        cfg = dynwall.load_config()
        self.assertTrue(0.5 <= cfg["frame_seconds"] <= 10.0)
        self.assertTrue(1 <= cfg["frames"] <= 120)


class TestArtDirection(unittest.TestCase):
    def test_vignette_keeps_the_center_bright_and_gently_darkens_edges(self):
        spec = {"gradient": ["#a0a0a0", "#a0a0a0"], "mesh": {"style": "none"},
                "landscape": {"style": "none"}, "grain": 0, "vignette": .3}
        with patch.object(dynwall, "W", 160), patch.object(dynwall, "H", 80):
            image = dynwall.compose(dynwall.build_scene(spec), 0, 0)
        self.assertGreater(image.getpixel((80, 40))[0], 155)
        self.assertTrue(130 < image.getpixel((0, 0))[0] < image.getpixel((80, 40))[0])


    def test_offline_scenes_have_rich_distinct_day_phase_palettes(self):
        palettes = set()
        for hour in (2, 7, 12, 18):
            spec = dynwall.fallback_spec(datetime(2026, 10, 30, hour), "clear")
            self.assertEqual(len(spec["gradient"]), 5)
            self.assertIsInstance(spec["glow"], dict)
            self.assertEqual(spec["landscape"]["style"], "hills")
            self.assertLessEqual(spec["vignette"], .35)
            json.dumps(spec, allow_nan=False)
            palettes.add(tuple(spec["gradient"]))
        self.assertEqual(len(palettes), 4)

    def test_offline_palette_evolves_smoothly_and_takes_seasonal_inspiration(self):
        autumn = dynwall.fallback_spec(datetime(2026, 10, 30, 12), "clear")
        summer = dynwall.fallback_spec(datetime(2026, 7, 30, 12), "clear")
        self.assertNotEqual(autumn["gradient"], summer["gradient"])
        before = dynwall.fallback_spec(datetime(2026, 10, 30, 17, 59), "clear")
        after = dynwall.fallback_spec(datetime(2026, 10, 30, 18), "clear")
        for a, b in zip(before["gradient"], after["gradient"]):
            self.assertLess(max(abs(x-y) for x,y in zip(dynwall.hex_rgb(a), dynwall.hex_rgb(b))), 5)

    def test_landscape_adds_depth_below_the_skyline_in_the_static_fallback(self):
        spec = {"gradient": ["#728ba2", "#b5c1c8"], "mesh": {"style": "none"},
                "grain": 0, "vignette": 0, "landscape": {"style": "hills", "height": .2, "mist": .5}}
        with patch.object(dynwall, "W", 320), patch.object(dynwall, "H", 120):
            sky = dynwall.compose(dynwall.build_scene(spec, landscape_enabled=False), 0, 0)
            hills = dynwall.compose(dynwall.build_scene(spec), 0, 0)
        delta = ImageChops.difference(sky, hills)
        self.assertIsNone(delta.crop((0, 0, 320, 75)).getbbox())
        self.assertGreater(sum(ImageStat.Stat(delta.crop((0, 95, 320, 120))).mean), 10)

    def test_single_pixel_canvas_renders(self):
        with patch.object(dynwall, "W", 1), patch.object(dynwall, "H", 1):
            image = dynwall.compose(dynwall.build_scene({"gradient": ["#123456", "#789abc"]}), 0, 0)
        self.assertEqual(image.size, (1, 1))


class TestMoon(unittest.TestCase):
    def test_crater_shading_does_not_punch_transparent_holes_in_the_moon(self):
        spec = {"gradient": ["#121e30", "#344050"],
                "celestial": {"type": "moon", "size": .15},
                "grain": 0, "mesh": {"style": "none"}}
        with patch.object(dynwall, "W", 320), patch.object(dynwall, "H", 240):
            tile = dynwall.build_scene(spec)["cel_tile"]
        center = tile.width // 2
        interior = tile.getchannel("A").crop((center-16, center-16, center+16, center+16))
        self.assertGreaterEqual(interior.getextrema()[0], 230)


if __name__ == "__main__":
    unittest.main()
