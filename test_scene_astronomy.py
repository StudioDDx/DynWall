"""Astronomy and observed-air lighting for the procedural renderer."""
import copy
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import ImageStat
import dynwall_astronomy as astronomy
from test_themes import app


class SceneAstronomyTests(unittest.TestCase):
    def snapshot(self, **current):
        return {'latitude': 35.95, 'longitude': -83.92, 'current': current}

    def when(self, month=6, day=15, hour=16):
        return datetime(2026, month, day, hour, tzinfo=timezone.utc)

    def render(self, spec):
        spec = copy.deepcopy(spec)
        spec['grain'] = 0
        with patch.object(app, 'W', 160), patch.object(app, 'H', 90), \
             patch.object(app.time, 'time', return_value=1800000000):
            return app.compose(app.build_scene(spec), 0, 0)

    def test_summer_solar_day_and_midnight_across_backgrounds(self):
        for style in ('ridges', 'alpine', 'dunes', 'ocean', 'sky'):
            with self.subTest(style=style):
                cfg = dict(app.DEFAULTS, background=style)
                # Deliberately opposite isNight flags and UTC clock heuristics.
                day = app.background_spec(self.when(hour=21), cfg, 'clear', self.snapshot(isNight=True))
                night = app.background_spec(self.when(day=16, hour=4), cfg, 'clear', self.snapshot(isNight=False))
                self.assertEqual(day['sky_phase'], 'day')
                self.assertEqual(day['gradient'][0], {'ridges': '#234961', 'alpine': '#204b65',
                    'dunes': '#386274', 'ocean': '#1e506b', 'sky': '#234961'}[style])
                self.assertEqual(day['celestial']['type'], 'sun')
                self.assertEqual(night['sky_phase'], 'night')
                self.assertEqual(night['celestial']['type'], 'moon')
                dm = ImageStat.Stat(self.render(day)).mean
                nm = ImageStat.Stat(self.render(night)).mean
                self.assertLess(sum(nm), sum(dm))
                self.assertGreater(nm[2] / nm[0], dm[2] / dm[0])

    def test_full_moon_adds_restrained_silver_light_to_composition(self):
        full = app.fallback_spec(self.when(11, 24, 4), 'clear', snapshot=self.snapshot())
        new = app.fallback_spec(self.when(11, 10, 4), 'clear', snapshot=self.snapshot())
        self.assertGreater(full['moonlight'], new['moonlight'])
        self.assertLessEqual(full['moonlight'], .15)
        unlit = dict(full, moonlight=0)
        self.assertNotEqual(self.render(full).tobytes(), self.render(unlit).tobytes())
        self.assertNotEqual(self.render(full).tobytes(), self.render(new).tobytes())

    def test_humidity_and_low_visibility_increase_valley_fog(self):
        specs = [app.fallback_spec(self.when(), 'clear', snapshot=snapshot) for snapshot in
                 (self.snapshot(humidity=0, visibilityKm=20), self.snapshot(humidity=100, visibilityKm=20),
                  self.snapshot(humidity=100, visibilityKm=1))]
        for a, b in zip(specs, specs[1:]):
            self.assertLess(a['landscape']['fog_scale'], b['landscape']['fog_scale'])
            self.assertNotEqual(self.render(a).tobytes(), self.render(b).tobytes())

    def test_without_coordinates_preserves_pinned_clock_specs(self):
        specs = [app.fallback_spec(datetime(2026, 6, 15, h, 30), 'clear', s)
                 for s in ('hills', 'alpine', 'dunes', 'ocean', 'none') for h in (0, 6, 7, 12, 18, 21)]
        self.assertEqual(hashlib.sha256(json.dumps(specs, sort_keys=True).encode()).hexdigest(),
                         '7080ebae00946e10cde445a5677debf8c85184d633eaed29043c75cf9b1e98fc')
        for snapshot in (None, {}, {'current': {'humidity': 100, 'visibilityKm': 0}},
                         {'latitude': float('nan'), 'longitude': -83.92},
                         {'latitude': 35.95, 'longitude': float('inf')}):
            self.assertEqual(app.fallback_spec(self.when(), 'clear'),
                             app.fallback_spec(self.when(), 'clear', snapshot=snapshot))

    def test_missing_ephem_uses_python_ephemeris(self):
        when = self.when()
        for error in (RuntimeError('ephem absent'), ImportError('ephem absent')):
            with self.subTest(error=type(error)), patch.object(astronomy, 'get_sky_state', side_effect=error):
                spec = app.fallback_spec(when, 'clear', snapshot=self.snapshot())
                expected = astronomy.approximate_sky_state(35.95, -83.92, when)
                self.assertEqual(spec['sky_phase'], expected.sky_phase)
                self.assertEqual(spec['celestial']['type'], 'sun' if expected.sun.elevation_deg > -.833 else 'moon')

    def test_solar_phase_boundaries_override_clock_and_theme(self):
        base = astronomy.get_sky_state(35.95, -83.92, self.when())
        for elevation, phase in ((-.832, 'day'), (-.833, 'civil-twilight'), (-6, 'nautical-twilight'),
                                 (-12, 'astronomical-twilight'), (-18, 'night')):
            sky = replace(base, sun=replace(base.sun, elevation_deg=elevation), sky_phase=phase)
            with patch.object(astronomy, 'get_sky_state', return_value=sky):
                spec = app.fallback_spec(self.when(), 'clear', snapshot=self.snapshot())
                theme = app.theme_spec(self.when(10, 30, 16), dict(app.DEFAULTS, theme='halloween'), self.snapshot())
            self.assertEqual(spec['sky_phase'], phase)
            self.assertEqual(spec['celestial']['type'], 'sun' if elevation > -.833 else 'moon')
            self.assertEqual(theme['celestial']['type'], spec['celestial']['type'])
            if phase == 'night':
                self.assertEqual(spec['gradient'][0], '#070f20')

    def test_moonlight_skips_day_new_and_below_horizon(self):
        base = astronomy.get_sky_state(35.95, -83.92, self.when(11, 24, 4))
        cases = (replace(base, sun=replace(base.sun, elevation_deg=-6)),
                 replace(base, moon=replace(base.moon, illuminated_fraction=0)),
                 replace(base, moon=replace(base.moon, elevation_deg=-1)))
        for sky in cases:
            with patch.object(astronomy, 'get_sky_state', return_value=sky):
                spec = app.fallback_spec(self.when(), 'clear', snapshot=self.snapshot())
            self.assertEqual(spec['moonlight'], 0)

    def test_cli_threads_snapshot_through_refresh_preview_and_animate(self):
        fixed = self.when(day=16, hour=4)
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return fixed
        cfg = dict(app.DEFAULTS, background='alpine', width=160, height=90,
                   allow_animation=True, provider='none')
        with tempfile.TemporaryDirectory() as td:
            cache = Path(td)
            with patch.object(app, 'datetime', Clock), patch.object(app, 'load_config', return_value=cfg), \
                 patch.object(app, 'load_weather', return_value=self.snapshot()), \
                 patch.object(app, 'CACHE_DIR', cache), patch.object(app, 'SPEC_CACHE', cache / 'spec.json'), \
                 patch.object(app, 'render_frames') as frames, \
                 patch.object(app, 'set_wallpaper', side_effect=AssertionError('desktop write')), \
                 patch.object(app, 'llm_spec', side_effect=AssertionError('network')):
                self.assertEqual(app.main(['--refresh-scene']), 0)
                document = json.loads((cache / 'scene.json').read_text())
                self.assertEqual(document['schemaVersion'], 1)
                self.assertTrue({'living', 'generatedAt', 'spec', 'weather', 'renderer',
                                 'sceneLibrary', 'packs', 'automaticSpec'} <= document.keys())
                self.assertEqual(document['spec']['sky_phase'], 'night')
                self.assertEqual(document['spec']['celestial']['type'], 'moon')
                self.assertEqual(document['spec']['gradient'][0], '#060e1a')
                self.assertEqual((cache / 'scene.json').stat().st_mode & 0o777, 0o600)
                self.assertEqual(app.main(['--animate', '1']), 0)
                self.assertEqual(frames.call_args.args[0]['sky_phase'], 'night')
                with patch.object(app, 'build_scene', wraps=app.build_scene) as build:
                    self.assertEqual(app.main(['--preview-output', str(cache / 'preview.png')]), 0)
                    self.assertEqual(build.call_args.args[0]['celestial']['type'], 'moon')

    def test_get_spec_automatic_fallback_uses_snapshot(self):
        fixed = self.when(hour=21)
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return fixed
        with tempfile.TemporaryDirectory() as td:
            with patch.object(app, 'datetime', Clock), patch.object(app, 'CACHE_DIR', Path(td)), \
                 patch.object(app, 'SPEC_CACHE', Path(td) / 'spec.json'), \
                 patch.object(app, 'llm_spec', return_value=None):
                spec = app.get_spec('clear', dict(app.DEFAULTS), self.snapshot())
                cached = app.get_spec('clear', dict(app.DEFAULTS), self.snapshot())
        self.assertEqual(spec['celestial']['type'], 'sun')
        self.assertEqual(spec['gradient'][0], '#234961')
        self.assertEqual(cached, spec)


if __name__ == '__main__':
    unittest.main()
