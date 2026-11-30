"""Cinematic still-based animation for service-owned full-scene landscape packs.

Used only for the opt-in smokies-cinematic pack. No GNOME Shell extension,
network access, shader execution or per-frame desktop mutations.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps


def _bounded(value, low, high) -> bool:
    return (type(value) in (int, float) and math.isfinite(value)
            and low <= value <= high)


def _current(weather: dict | None) -> dict:
    weather = weather if isinstance(weather, dict) else {}
    current = weather.get("current", {})
    return current if isinstance(current, dict) else {}


def _sky_state(now: datetime, weather: dict | None):
    """Topocentric sun/moon state, or None without observed coordinates.

    Prefers the accurate PyEphem ephemeris and falls back to the module's
    documented pure-Python approximation when PyEphem is unavailable.
    """
    weather = weather if isinstance(weather, dict) else {}
    lat, lon = weather.get("latitude"), weather.get("longitude")
    if not (_bounded(lat, -90, 90) and _bounded(lon, -180, 180)):
        return None
    when = now if now.tzinfo is not None else now.astimezone()
    when = when.astimezone(timezone.utc)
    from dynwall_astronomy import approximate_sky_state
    try:
        from dynwall_astronomy import get_sky_state
        return get_sky_state(lat, lon, when)
    except (ImportError, RuntimeError):
        return approximate_sky_state(lat, lon, when)


def _fallback_altitude(now: datetime) -> float:
    """Fixed-phase estimate used only when TopWeather has no coordinates."""
    hour = now.hour + now.minute / 60
    if 7 <= hour < 18:
        return 35.0
    if 6 <= hour < 7 or 18 <= hour < 19:
        return -2.0
    return -25.0


def _apply_moonlight(base: Image.Image, state, night: float) -> Image.Image:
    """Cool silver lift scaled by lunar phase and elevation; absent at new moon."""
    moon = getattr(state, "moon", None)
    if moon is None or moon.illuminated_fraction <= 0 or moon.elevation_deg <= 0:
        return base
    elevation = max(0.0, min(1.0, moon.elevation_deg / 60))
    strength = moon.illuminated_fraction * elevation * night
    if strength <= 0:
        return base
    overlay = Image.new("RGB", base.size, (122, 143, 172))
    base = Image.blend(base, overlay, 0.10 * strength)
    return ImageEnhance.Brightness(base).enhance(1 + 0.06 * strength)


def _base_image(source: Path, size: tuple[int, int], now: datetime,
                weather: dict | None = None) -> Image.Image:
    with Image.open(source) as image:
        base = ImageOps.fit(image.convert("RGB"), size, Image.Resampling.LANCZOS,
                            centering=(0.5, 0.48))
    current = _current(weather)
    state = _sky_state(now, weather)
    altitude = state.sun.elevation_deg if state is not None else _fallback_altitude(now)
    daylight = max(0.0, min(1.0, (altitude + 9) / 35))
    cloud_cover = current.get("cloudCover")
    clouds = cloud_cover / 100 if _bounded(cloud_cover, 0, 100) else 0
    humidity = current.get("humidity")
    humid = humidity / 100 if _bounded(humidity, 0, 100) else 0
    daylight *= 1 - 0.28 * clouds - 0.06 * humid
    dusk = max(0.0, 1 - abs(altitude - 1.0) / 17.0)
    # The source painting has a fixed sunset position. These color grades
    # change the ambience, NOT sun placement, shadow geometry or season.
    brightness = 0.24 + 0.76 * daylight
    base = ImageEnhance.Brightness(base).enhance(brightness)
    if daylight < 0.55:
        night = 1 - daylight / 0.55
        overlay = Image.new("RGB", size, (30, 53, 98))
        base = Image.blend(base, overlay, 0.28 * night)
        base = _apply_moonlight(base, state, night)
    elif dusk > 0:
        amber = Image.new("RGB", size, (192, 104, 69))
        base = Image.blend(base, amber, 0.065 * dusk)
    return base


def _fog_texture(size: tuple[int, int], seed: int,
                 band: tuple[float, float], blobs: int) -> Image.Image:
    """Soft translucent texture; horizontal tiling gives seamless loop motion."""
    width, height = size
    small = (max(64, width // 10), max(32, height // 10))
    rng = random.Random(seed)
    canvas = Image.new("L", small, 0)
    brush = ImageDraw.Draw(canvas)
    low, high = round(small[1] * band[0]), max(round(small[1] * band[0]) + 1,
                                              round(small[1] * band[1]))
    for _ in range(blobs):
        x = rng.randrange(small[0])
        y = rng.randrange(low, high)
        rx = rng.randrange(max(4, small[0] // 60), max(5, small[0] // 10))
        ry = rng.randrange(2, max(4, small[1] // 22))
        alpha = rng.randrange(18, 58)
        # Tile horizontally so rolls do not expose a seam.
        for shift in (-small[0], 0, small[0]):
            brush.ellipse((x+shift-rx, y-ry, x+shift+rx, y+ry), fill=alpha)
    canvas = canvas.filter(ImageFilter.GaussianBlur(max(2, small[1] / 70)))
    return canvas.resize(size, Image.Resampling.BILINEAR)


def _mix(start: tuple, end: tuple, amount: float) -> tuple:
    return tuple(round(a + (b - a) * amount) for a, b in zip(start, end))


def _fog_color(state) -> tuple:
    """Fog tint follows the sky: warm at golden hour, cool blue at night."""
    if state is None:
        return (185, 195, 204)
    sun = state.sun.elevation_deg
    day = (185, 195, 204)
    dusk = (206, 184, 158)
    night = (146, 160, 184)
    if sun >= 6:
        return _mix(dusk, day, min(1.0, (sun - 6) / 12))
    if sun >= -0.833:
        return _mix(night, dusk, (sun + 0.833) / 6.833)
    return night


def _fog_strength(weather: dict | None) -> float:
    """Density rises with humidity, overcast, precipitation and low visibility."""
    current = _current(weather)
    cloud_cover = current.get("cloudCover")
    clouds = cloud_cover / 100 if _bounded(cloud_cover, 0, 100) else 0.35
    humidity = current.get("humidity")
    humid = humidity / 100 if _bounded(humidity, 0, 100) else 0.5
    visibility = current.get("visibilityKm")
    vis = 1 - visibility / 20 if _bounded(visibility, 0, 20) else 0.25
    rate = 0.0
    for field in ("precipitation", "rain", "snowfall"):
        value = current.get(field)
        if type(value) in (int, float) and math.isfinite(value) and value >= 0:
            rate = max(rate, value)
    precip = min(1.0, rate / 2.0)
    return max(0.4, min(1.5, 0.55 + 0.5 * humid + 0.35 * vis + 0.25 * clouds + 0.2 * precip))


def build_frames(source: Path, target: Path, size: tuple[int, int], count: int,
                 clock: datetime | None = None, weather: dict | None = None) -> list[Path]:
    """Write independent fully-rendered frames into an empty generation directory."""
    if not 1 <= count <= 120:
        raise ValueError("frame count out of range")
    if min(size) < 1 or max(size) > 15360:
        raise ValueError("invalid canvas size")
    now = clock or datetime.now()
    base = _base_image(source, size, now, weather).convert("RGBA")
    state = _sky_state(now, weather)
    strength = _fog_strength(weather)
    color = _fog_color(state)
    # Two depth layers drift at different speeds for parallax; both wrap.
    layers = (
        (_fog_texture(size, 35172, (0.30, 0.62), 110), 0.05, 0.0, 0.80),
        (_fog_texture(size, 8419, (0.45, 0.80), 90), 0.09, 1 / 3, 0.55),
    )
    result = []
    target.mkdir(parents=True, exist_ok=False)
    for index in range(count):
        phase = index / count
        frame = base
        for texture, amplitude, phase_shift, gain in layers:
            offset = round(size[0] * amplitude * math.sin((phase + phase_shift) * math.tau))
            opacity = 0.88 + 0.12 * math.cos((phase + phase_shift) * math.tau)
            alpha = ImageChops.offset(texture, offset, 0).point(
                lambda v, k=strength * opacity * gain: min(100, round(v * k)))
            veil = Image.new("RGBA", size, (*color, 0))
            veil.putalpha(alpha)
            frame = Image.alpha_composite(frame, veil)
        filename = target / f"f{index:03d}.png"
        frame.convert("RGB").save(filename, "PNG", optimize=False)
        result.append(filename)
    return result
