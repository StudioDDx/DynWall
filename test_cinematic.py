"""Tests for opt-in cinematic wallpaper animation, independent of a GNOME session."""
import importlib.machinery
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image, ImageChops

from dynwall_cinematic import (build_frames, _base_image, _sky_state, _fog_color,
                               _fog_strength, _celestial_xy, _draw_celestial,
                               _moon_sprite, _snow_cover, SNOW_COVER_THRESHOLD)
from dynwall_astronomy import BodyState, MoonState, SkyState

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


class CelestialTests(unittest.TestCase):
    KNOXVILLE = {"latitude": 35.95, "longitude": -83.92}

    def test_projection_keeps_bodies_in_the_painted_sector(self):
        size = (1600, 900)
        afternoon = _sky_state(datetime(2026, 6, 21, 20, tzinfo=timezone.utc), self.KNOXVILLE)
        morning = _sky_state(datetime(2026, 6, 21, 12, tzinfo=timezone.utc), self.KNOXVILLE)
        xy = _celestial_xy(afternoon.sun.azimuth_deg, afternoon.sun.elevation_deg, size, .3)
        self.assertIsNotNone(xy)
        self.assertGreater(xy[0], size[0] / 2)  # west is the right half of a WSW panorama
        self.assertLess(xy[1], size[1] * .3)   # above the distant ridgeline
        self.assertIsNone(_celestial_xy(morning.sun.azimuth_deg, morning.sun.elevation_deg,
                                        size, .3))

    def test_moon_phase_mask_covers_the_illuminated_fraction(self):
        for fraction, waxing in ((.5, True), (.75, True), (1.0, False), (.25, False)):
            with self.subTest(fraction=fraction, waxing=waxing):
                sprite = _moon_sprite(20, fraction, waxing)
                cx, cy = sprite.width / 2, sprite.height / 2
                lit = total = 0
                lit_x = 0.0
                for x in range(0, sprite.width, 2):
                    for y in range(0, sprite.height, 2):
                        if (x - cx) ** 2 + (y - cy) ** 2 <= 18 ** 2:
                            total += 1
                            if sprite.getpixel((x, y))[3] > 100:
                                lit += 1
                                lit_x += x
                share = lit / total
                self.assertAlmostEqual(share, fraction, delta=.12)
                if .1 < fraction < .95:
                    mean_x = lit_x / lit
                    side = mean_x - cx
                    self.assertGreater(side, 0) if waxing else self.assertLess(side, 0)

    def test_draw_celestial_places_sun_and_moon_from_ephemeris_state(self):
        state = SkyState(
            sun=BodyState(azimuth_deg=220.0, elevation_deg=30.0, visible=True,
                          angular_diameter_deg=.533),
            moon=MoonState(azimuth_deg=250.0, elevation_deg=45.0, visible=True,
                           angular_diameter_deg=.518, illuminated_fraction=.75,
                           waxing=True, phase_angle_deg=120.0),
            sky_phase="day")
        size = (400, 225)
        frame = _draw_celestial(Image.new("RGBA", size, (10, 10, 30, 255)),
                                state, size, .3, {})
        sun_x, sun_y = _celestial_xy(220.0, 30.0, size, .3)
        self.assertGreater(frame.getpixel((round(sun_x), round(sun_y)))[0], 140)
        moon_x, moon_y = _celestial_xy(250.0, 45.0, size, .3)
        moon_pixel = frame.getpixel((round(moon_x), round(moon_y)))
        self.assertGreater(moon_pixel[2], 140)  # cool pale moonlight

    def test_new_moon_and_sun_below_horizon_draw_nothing(self):
        state = SkyState(
            sun=BodyState(azimuth_deg=220.0, elevation_deg=-12.0, visible=False,
                          angular_diameter_deg=.533),
            moon=MoonState(azimuth_deg=250.0, elevation_deg=45.0, visible=True,
                           angular_diameter_deg=.518, illuminated_fraction=.001,
                           waxing=True, phase_angle_deg=1.0),
            sky_phase="night")
        size = (400, 225)
        frame = _draw_celestial(Image.new("RGBA", size, (10, 10, 30, 255)),
                                state, size, .3, {})
        self.assertEqual(frame.getpixel((200, 60)), (10, 10, 30, 255))

    def test_celestial_requires_the_pack_flag(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "source.png"
            Image.new("RGB", (180, 100), (40, 85, 116)).save(source)
            clock = datetime(2026, 6, 21, 20, tzinfo=timezone.utc)
            weather = dict(self.KNOXVILLE, current={"cloudCover": 10})
            plain = build_frames(source, root / "a", (180, 100), 1,
                                 clock=clock, weather=weather)[0]
            dynamic = build_frames(source, root / "b", (180, 100), 1, clock=clock,
                                   weather=weather, pack={"celestial": "dynamic"})[0]
            with Image.open(plain) as a, Image.open(dynamic) as b:
                self.assertIsNotNone(ImageChops.difference(a, b).getbbox())
            absent = build_frames(source, root / "c", (180, 100), 1, clock=clock,
                                  weather=weather, pack={})[0]
            with Image.open(plain) as a, Image.open(absent) as b:
                self.assertIsNone(ImageChops.difference(a, b).getbbox())

    def test_authored_night_art_replaces_day_art_after_twilight(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "source.png"
            night = root / "night.png"
            Image.new("RGB", (180, 100), (200, 40, 40)).save(source)
            Image.new("RGB", (180, 100), (40, 40, 200)).save(night)
            weather = dict(self.KNOXVILLE, current={"cloudCover": 10})
            pack = {"nightForeground": str(night), "horizon": .3}
            day = build_frames(source, root / "day", (180, 100), 1,
                               clock=datetime(2026, 6, 21, 16, tzinfo=timezone.utc),
                               weather=weather, pack=pack)[0]
            night_frame = build_frames(source, root / "night", (180, 100), 1,
                                       clock=datetime(2026, 6, 21, 4, tzinfo=timezone.utc),
                                       weather=weather, pack=pack)[0]
            with Image.open(day) as a, Image.open(night_frame) as b:
                day_pixel, night_pixel = a.getpixel((90, 50)), b.getpixel((90, 50))
            self.assertGreater(day_pixel[0], day_pixel[2])
            self.assertGreater(night_pixel[2], night_pixel[0])

    def _variant_pack(self, root):
        art = {"midday.png": (120, 160, 200), "snow.png": (235, 235, 240),
               "snow-night.png": (60, 60, 90), "spring.png": (100, 180, 80)}
        for name, color in art.items():
            Image.new("RGB", (180, 100), color).save(root / name)
        return {"horizon": .3, "middayForeground": str(root / "midday.png"),
                "snowForeground": str(root / "snow.png"),
                "snowNightForeground": str(root / "snow-night.png"),
                "springForeground": str(root / "spring.png")}

    def _center(self, frame):
        with Image.open(frame) as image:
            return image.convert("RGB").getpixel((90, 50))

    def test_midday_art_selected_by_high_sun(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "source.png"
            Image.new("RGB", (180, 100), (200, 120, 40)).save(source)
            pack = self._variant_pack(root)
            weather = dict(self.KNOXVILLE, current={"cloudCover": 10})
            common = dict(weather=weather, pack=pack, snow_state=str(root / "snow.json"))
            high = build_frames(source, root / "a", (180, 100), 1,
                                clock=datetime(2026, 12, 1, 17, tzinfo=timezone.utc),
                                **common)[0]
            low = build_frames(source, root / "b", (180, 100), 1,
                               clock=datetime(2026, 12, 1, 21, 30, tzinfo=timezone.utc),
                               **common)[0]
            high_pixel, low_pixel = self._center(high), self._center(low)
            self.assertGreater(high_pixel[2], high_pixel[0])   # neutral blue midday art
            self.assertGreater(low_pixel[0], low_pixel[2])      # golden base near dusk

    def test_snow_cover_accumulates_and_melts(self):
        with tempfile.TemporaryDirectory() as td:
            state = str(Path(td) / "snow.json")
            snowing = dict(self.KNOXVILLE, current={"cloudCover": 90, "temp": -3, "snowfall": 1.2})
            thawing = dict(self.KNOXVILLE, current={"cloudCover": 10, "temp": 10, "snowfall": 0})
            start = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
            self.assertLess(_snow_cover(snowing, start, path=state), .1)
            settled = _snow_cover(snowing, start + timedelta(hours=2), path=state)
            self.assertGreaterEqual(settled, SNOW_COVER_THRESHOLD)
            melted = _snow_cover(thawing, start + timedelta(hours=4), path=state)
            self.assertLess(melted, SNOW_COVER_THRESHOLD)

    def test_snow_variants_swap_day_and_night_art(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "source.png"
            Image.new("RGB", (180, 100), (200, 120, 40)).save(source)
            Image.new("RGB", (180, 100), (10, 12, 40)).save(root / "night.png")
            pack = self._variant_pack(root)
            pack["nightForeground"] = str(root / "night.png")
            state = str(root / "snow.json")
            snowing = dict(self.KNOXVILLE, current={"cloudCover": 90, "temp": -3, "snowfall": 1.2})
            start = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
            _snow_cover(snowing, start, path=state)
            _snow_cover(snowing, start + timedelta(hours=2), path=state)
            day_clock = datetime(2026, 12, 1, 17, tzinfo=timezone.utc)
            night_clock = datetime(2026, 12, 1, 5, tzinfo=timezone.utc)
            snowy_day = build_frames(source, root / "sd", (180, 100), 1,
                                     clock=day_clock, weather=snowing, pack=pack,
                                     snow_state=state)[0]
            snowy_night = build_frames(source, root / "sn", (180, 100), 1,
                                       clock=night_clock, weather=snowing, pack=pack,
                                       snow_state=state)[0]
            bare_state = str(root / "bare.json")
            bare_day = build_frames(source, root / "bd", (180, 100), 1,
                                    clock=day_clock, weather=snowing, pack=pack,
                                    snow_state=bare_state)[0]
            bare_night = build_frames(source, root / "bn", (180, 100), 1,
                                      clock=night_clock, weather=snowing, pack=pack,
                                      snow_state=bare_state)[0]
            self.assertGreater(sum(self._center(snowy_day)), sum(self._center(bare_day)))
            self.assertGreater(self._center(snowy_night)[1],
                               self._center(bare_night)[1] + 15)

    def test_spring_art_selected_by_green_season(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "source.png"
            Image.new("RGB", (180, 100), (200, 120, 40)).save(source)
            pack = self._variant_pack(root)
            weather = dict(self.KNOXVILLE, current={"cloudCover": 10})
            spring = build_frames(source, root / "a", (180, 100), 1,
                                  clock=datetime(2026, 4, 15, 17, tzinfo=timezone.utc),
                                  weather=weather, pack=pack,
                                  snow_state=str(root / "s.json"))[0]
            winter = build_frames(source, root / "b", (180, 100), 1,
                                  clock=datetime(2026, 1, 15, 21, tzinfo=timezone.utc),
                                  weather=weather, pack=pack,
                                  snow_state=str(root / "s.json"))[0]
            spring_pixel, winter_pixel = self._center(spring), self._center(winter)
            self.assertGreater(spring_pixel[1], spring_pixel[0])   # green art in April
            self.assertGreater(winter_pixel[0], winter_pixel[1])  # golden base in January

    def test_overcast_hides_the_sun_disc(self):
        state = SkyState(
            sun=BodyState(azimuth_deg=220.0, elevation_deg=30.0, visible=True,
                          angular_diameter_deg=.533),
            moon=MoonState(azimuth_deg=250.0, elevation_deg=45.0, visible=True,
                           angular_diameter_deg=.518, illuminated_fraction=.75,
                           waxing=True, phase_angle_deg=120.0),
            sky_phase="day")
        size = (400, 225)
        xy = _celestial_xy(220.0, 30.0, size, .3)
        overcast = _draw_celestial(Image.new("RGBA", size, (10, 10, 30, 255)),
                                   state, size, .3, {},
                                   {"current": {"cloudCover": 95}})
        self.assertLess(overcast.getpixel((round(xy[0]), round(xy[1])))[0], 60)
        clear = _draw_celestial(Image.new("RGBA", size, (10, 10, 30, 255)),
                                state, size, .3, {},
                                {"current": {"cloudCover": 20}})
        self.assertGreater(clear.getpixel((round(xy[0]), round(xy[1])))[0], 140)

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
            fake_pack = {"foreground": str(art), "id": "smokies-cinematic",
                         "scene": "full"}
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
