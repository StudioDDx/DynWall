"""Tests for opt-in cinematic wallpaper animation, independent of a GNOME session."""
import importlib.machinery
import importlib.util
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image, ImageChops

from dynwall_cinematic import build_frames, _base_image, _sky_state, _fog_color, _fog_strength

ROOT = Path(__file__).resolve().parent


def load_cli():
    loader = importlib.machinery.SourceFileLoader("dynwall_cinematic_contract", str(ROOT / "dynwall"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class CinematicTests(unittest.TestCase):
    def test_frames_are_distinct_and_well_formed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "source.png"
            Image.new("RGBA", (180, 100), (40, 85, 116, 254)).save(source)
            files = build_frames(source, root / "render", (180, 100), 6,
                                 clock=datetime(2026, 9, 18, 16),
                                 weather={"current": {"cloudCover": 90}})
            self.assertEqual(len(files), 6)
            with Image.open(files[0]) as first, Image.open(files[2]) as other:
                self.assertEqual(first.size, (180, 100))
                self.assertIsNotNone(ImageChops.difference(first, other).getbbox())

    def test_solar_elevation_tracks_real_clock_and_location(self):
        coordinates = {"latitude": 35.95, "longitude": -83.92}
        day = _sky_state(datetime(2026, 6, 21, 16, tzinfo=timezone.utc), coordinates)
        night = _sky_state(datetime(2026, 6, 21, 4, tzinfo=timezone.utc), coordinates)
        self.assertGreater(day.sun.elevation_deg, 55)
        self.assertLess(night.sun.elevation_deg, -10)
        self.assertEqual(day.sky_phase, "day")
        self.assertEqual(night.sky_phase, "night")
        self.assertIsNone(_sky_state(datetime(2026, 6, 21, 16, tzinfo=timezone.utc), {}))

    def test_full_moon_night_is_brighter_than_new_moon_night(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "source.png"
            Image.new("RGB", (60, 40), (190, 145, 95)).save(source)
            location = {"latitude": 35.95, "longitude": -83.92,
                        "current": {"cloudCover": 10}}
            full = _sky_state(datetime(2026, 11, 24, 4, tzinfo=timezone.utc), location)
            new = _sky_state(datetime(2026, 11, 10, 4, tzinfo=timezone.utc), location)
            self.assertGreater(full.moon.illuminated_fraction, 0.9)
            self.assertLess(new.moon.illuminated_fraction, 0.1)
            self.assertGreater(full.moon.elevation_deg, 0)
            full_night = _base_image(source, (60, 40),
                                     datetime(2026, 11, 24, 4, tzinfo=timezone.utc), location)
            new_night = _base_image(source, (60, 40),
                                    datetime(2026, 11, 10, 4, tzinfo=timezone.utc), location)
            self.assertGreater(sum(full_night.getpixel((30, 20))),
                               sum(new_night.getpixel((30, 20))))

    def test_fog_strength_rises_with_humidity_and_low_visibility(self):
        dry = {"current": {"cloudCover": 10, "humidity": 20, "visibilityKm": 30}}
        humid = {"current": {"cloudCover": 90, "humidity": 95,
                             "visibilityKm": 2, "precipitation": 1.5}}
        self.assertLess(_fog_strength(dry), _fog_strength({}))
        self.assertLess(_fog_strength({}), _fog_strength(humid))

    def test_fog_color_is_warm_at_dusk_and_cool_at_night(self):
        location = {"latitude": 35.95, "longitude": -83.92}
        dusk = _sky_state(datetime(2026, 6, 22, 0, 20, tzinfo=timezone.utc), location)
        night = _sky_state(datetime(2026, 6, 21, 4, tzinfo=timezone.utc), location)
        self.assertGreater(dusk.sun.elevation_deg, 0)
        self.assertLess(dusk.sun.elevation_deg, 6)
        warm = _fog_color(dusk)
        cool = _fog_color(night)
        self.assertGreater(warm[0], warm[2])  # red dominates blue at golden hour
        self.assertGreater(cool[2], cool[0])  # blue dominates red at night

    def test_foggy_weather_veils_frames_more_than_dry_weather(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "source.png"
            Image.new("RGB", (180, 100), (40, 85, 116)).save(source)
            clock = datetime(2026, 9, 18, 16)
            dry = {"current": {"cloudCover": 10, "humidity": 20, "visibilityKm": 30}}
            humid = {"current": {"cloudCover": 90, "humidity": 95,
                                 "visibilityKm": 2, "precipitation": 1.5}}
            haze = {}
            for label, weather in (("dry", dry), ("humid", humid)):
                base = _base_image(source, (180, 100), clock, weather)
                frame = build_frames(source, root / label, (180, 100), 1,
                                     clock=clock, weather=weather)[0]
                with Image.open(frame) as image:
                    rendered = image.convert("RGB")
                total = samples = 0
                for x in range(0, 180, 10):
                    for y in range(0, 100, 10):
                        a = rendered.getpixel((x, y))
                        b = base.getpixel((x, y))
                        total += sum(abs(a[i] - b[i]) for i in range(3))
                        samples += 1
                haze[label] = total / samples
            self.assertGreater(haze["humid"], haze["dry"])

    def test_daylight_and_night_ambient_grades_are_distinct(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "source.png"
            Image.new("RGB", (60, 40), (190, 145, 95)).save(source)
            location = {"latitude": 35.95, "longitude": -83.92,
                        "current": {"cloudCover": 10}}
            day = _base_image(source, (60, 40),
                              datetime(2026, 6, 21, 16, tzinfo=timezone.utc), location)
            night = _base_image(source, (60, 40),
                                datetime(2026, 6, 21, 4, tzinfo=timezone.utc), location)
            self.assertGreater(sum(day.getpixel((30, 20))),
                               sum(night.getpixel((30, 20))))

    def test_bad_source_or_count_does_not_publish_frames(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            with self.assertRaises(ValueError):
                build_frames(root / "missing.png", root / "output", (64, 64), 0)
            self.assertFalse((root / "output").exists())

    def test_cinematic_pack_uses_service_renderer(self):
        cli = load_cli()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            art = root / "foreground.png"
            Image.new("RGBA", (100, 60), (25, 90, 45, 254)).save(art)
            cfg = dict(cli.DEFAULTS, landscape_pack="smokies-cinematic",
                       landscape_enabled=True, frames=2, frame_seconds=2.0)
            from unittest.mock import MagicMock
            fake_pack = {"foreground": str(art), "id": "smokies-cinematic"}
            with patch.object(cli, "CACHE_DIR", root), \
                 patch.object(cli, "W", 100), patch.object(cli, "H", 60), \
                 patch("dynwall_living.load_pack", return_value=fake_pack), \
                 patch("dynwall_living.pack_directory", return_value=root), \
                 patch.object(cli, "set_wallpaper") as update:
                cli.render_service_slideshow({}, cfg)
            update.assert_called_once()
            out = update.call_args.args[0]
            self.assertTrue(out.exists())
            self.assertEqual(len(list(out.parent.glob("f*.png"))), 2)


if __name__ == "__main__":
    unittest.main()
