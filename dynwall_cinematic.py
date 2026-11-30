"""Cinematic still-based animation for service-owned full-scene landscape packs.

Used only for the opt-in smokies-cinematic pack. No GNOME Shell extension,
network access, shader execution or per-frame desktop mutations.

Packs that declare ``"celestial": "dynamic"`` carry no baked sun or moon in
their artwork; this renderer composites both at topocentric ephemeris
positions instead, with the lunar phase carved from the real terminator.
"""
from datetime import datetime, timezone
from pathlib import Path
import json
import math
import os
import random
import tempfile


from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps

# The painted panorama faces west-southwest; bodies outside this sector stay
# behind the viewer, and the left edge is framed by a foreground tree, so
# projected bodies there are treated as occluded by the painting itself.
FACING_AZIMUTH_DEG = 245.0
HORIZONTAL_FOV_DEG = 120.0
CELESTIAL_LEFT_MARGIN = 0.18
DEFAULT_HORIZON = 0.56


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
                weather: dict | None = None, night_art: bool = False) -> Image.Image:
    with Image.open(source) as image:
        base = ImageOps.fit(image.convert("RGB"), size, Image.Resampling.LANCZOS,
                            centering=(0.5, 0.48))
    if night_art:
        # Authored night art already carries its own light and moonlit sky;
        # dim only for observed weather, never re-grade the palette.
        cloud_cover = _current(weather).get("cloudCover")
        clouds = cloud_cover / 100 if _bounded(cloud_cover, 0, 100) else 0
        return ImageEnhance.Brightness(base).enhance(1 - 0.18 * clouds)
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


def _celestial_xy(azimuth_deg: float, elevation_deg: float,
                  size: tuple[int, int], horizon: float):
    """Project a body into the painted sky; None when outside the panorama."""
    delta = (azimuth_deg - FACING_AZIMUTH_DEG + 180.0) % 360.0 - 180.0
    if abs(delta) > HORIZONTAL_FOV_DEG / 2:
        return None
    x = size[0] * (0.5 + delta / HORIZONTAL_FOV_DEG)
    if x < size[0] * CELESTIAL_LEFT_MARGIN:
        return None  # the foreground tree occludes the painted left edge
    y = size[1] * horizon * (1.0 - elevation_deg / 90.0)
    return x, y


def _paste_centered(frame: Image.Image, sprite: Image.Image, xy) -> Image.Image:
    x, y = xy
    frame.paste(sprite, (round(x - sprite.width / 2), round(y - sprite.height / 2)),
                sprite)
    return frame


def _sun_sprite(radius: int) -> Image.Image:
    """Painterly warm sun disc with a soft halo on a transparent canvas."""
    halo = max(8, radius * 4)
    canvas = Image.new("RGBA", (halo * 2, halo * 2), (0, 0, 0, 0))
    brush = ImageDraw.Draw(canvas)
    for scale, alpha in ((4.0, 22), (2.6, 54), (1.6, 108)):
        r = radius * scale
        brush.ellipse((halo - r, halo - r, halo + r, halo + r),
                      fill=(255, 202, 128, alpha))
    brush.ellipse((halo - radius, halo - radius, halo + radius, halo + radius),
                  fill=(255, 243, 216, 255))
    return canvas.filter(ImageFilter.GaussianBlur(max(1, radius * 0.25)))


def _phase_mask(size: tuple[int, int], center: tuple[int, int], radius: int,
                fraction: float, waxing: bool) -> Image.Image:
    """Lit-region mask: lit half-disc plus or minus the terminator ellipse.

    The terminator's semi-minor axis is radius * |2*fraction - 1|, so the lit
    area is exactly the illuminated fraction, and blurring keeps it painterly.
    """
    cx, cy = center
    mask = Image.new("L", size, 0)
    brush = ImageDraw.Draw(mask)
    if waxing:
        brush.rectangle((cx, 0, size[0], size[1]), fill=255)
    else:
        brush.rectangle((0, 0, cx, size[1]), fill=255)
    b = radius * abs(2.0 * fraction - 1.0)
    brush.ellipse((cx - b, cy - radius, cx + b, cy + radius),
                  fill=255 if fraction >= 0.5 else 0)
    return mask.filter(ImageFilter.GaussianBlur(max(1, radius * 0.12)))


def _moon_sprite(radius: int, fraction: float, waxing: bool) -> Image.Image:
    """Pale full disc with subtle maria, masked to the real lunar phase."""
    halo = max(8, radius * 3)
    size = (halo * 2, halo * 2)
    glow = Image.new("RGBA", size, (0, 0, 0, 0))
    halo_alpha = max(0, min(40, round(40 * fraction)))
    ImageDraw.Draw(glow).ellipse((0, 0, size[0] - 1, size[1] - 1),
                                  fill=(198, 214, 238, halo_alpha))
    glow = glow.filter(ImageFilter.GaussianBlur(max(2, radius * 0.5)))

    disc = Image.new("RGBA", size, (0, 0, 0, 0))
    brush = ImageDraw.Draw(disc)
    brush.ellipse((halo - radius, halo - radius, halo + radius, halo + radius),
                  fill=(233, 237, 246, 255))
    for ox, oy, scale, alpha in ((-0.28, 0.18, 0.38, 26), (0.22, -0.24, 0.26, 20)):
        r = radius * scale
        marias = Image.new("RGBA", size, (0, 0, 0, 0))
        ImageDraw.Draw(marias).ellipse(
            (halo + ox * radius - r, halo + oy * radius - r,
             halo + ox * radius + r, halo + oy * radius + r),
            fill=(196, 205, 222, alpha))
        disc = Image.alpha_composite(disc, marias)
    mask = _phase_mask(size, (halo, halo), radius, fraction, waxing)
    disc.putalpha(ImageChops.multiply(disc.split()[3], mask))
    glow.alpha_composite(disc)
    return glow.filter(ImageFilter.GaussianBlur(max(1, radius * 0.06)))


def _pack_sprite(path, radius: int) -> Image.Image | None:
    """Load an authored sprite PNG, scaled so its disc matches the visual radius."""
    if not isinstance(path, (str, Path)) or not str(path):
        return None
    try:
        with Image.open(Path(path)) as sprite:
            if sprite.format != "PNG" or sprite.mode != "RGBA":
                return None
            sprite = sprite.copy()
    except (OSError, SyntaxError, ValueError):
        return None
    # Authored sprites place the disc at about one third of the canvas width.
    target = max(16, radius * 6)
    return sprite.resize((target, max(1, round(target * sprite.height / sprite.width))),
                         Image.Resampling.LANCZOS)


def _apply_phase(sprite: Image.Image, fraction: float, waxing: bool) -> Image.Image:
    """Carve the real lunar terminator out of an authored full-moon sprite."""
    radius = max(1, round(sprite.width / 6))
    mask = _phase_mask(sprite.size, (sprite.width // 2, sprite.height // 2),
                       radius, fraction, waxing)
    result = sprite.copy()
    result.putalpha(ImageChops.multiply(result.split()[3], mask))
    return result


def _draw_celestial(frame: Image.Image, state, size: tuple[int, int],
                    horizon: float, pack: dict | None,
                    weather: dict | None = None) -> Image.Image:
    """Composite the ephemeris sun and moon over a baked-free sky."""
    if state is None:
        return frame
    pack = pack if isinstance(pack, dict) else {}
    # Heavy overcast hides the discs, exactly as it does outdoors.
    clouds = _current(weather).get("cloudCover")
    overcast = clouds / 100 if _bounded(clouds, 0, 100) else 0
    if state.sun.visible and overcast < 0.85:
        xy = _celestial_xy(state.sun.azimuth_deg, state.sun.elevation_deg,
                           size, horizon)
        if xy is not None:
            radius = max(3, round(size[1] * 0.030))
            sprite = _pack_sprite(pack.get("sunSprite"), radius) or _sun_sprite(radius)
            _paste_centered(frame, sprite, xy)
    moon = state.moon
    if moon.elevation_deg > 0 and moon.illuminated_fraction > 0.02 and overcast < 0.92:
        xy = _celestial_xy(moon.azimuth_deg, moon.elevation_deg, size, horizon)
        if xy is not None:
            radius = max(3, round(size[1] * 0.026))
            sprite = _pack_sprite(pack.get("moonSprite"), radius)
            sprite = (_apply_phase(sprite, moon.illuminated_fraction, moon.waxing)
                      if sprite is not None
                      else _moon_sprite(radius, moon.illuminated_fraction, moon.waxing))
            _paste_centered(frame, sprite, xy)
    return frame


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

SNOW_COVER_THRESHOLD = 0.35
MIDDAY_SUN_ELEVATION_DEG = 25.0


def _snow_cover(weather: dict | None, now: datetime, path=None) -> float:
    """Artistic settled-snow history in [0, 1] for the cinematic path.

    Builds with observed snowfall or freezing snow descriptions, melts in
    thawing air, resets when the observation location changes and never
    accumulates from stale observations. Scene dressing, not measured depth.
    """
    current = _current(weather)

    def _num(value):
        return value if type(value) in (int, float) and math.isfinite(value) else None

    lat, lon = _num((weather or {}).get("latitude")), _num((weather or {}).get("longitude"))
    key = f"{round(lat, 2)},{round(lon, 2)}" if lat is not None and lon is not None else "unknown"
    state_path = Path(path) if path else Path(
        os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache"))
    ) / "dynwall" / "snow-cover.json"
    cover, epoch = 0.0, now.timestamp()
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        if (isinstance(data, dict) and data.get("key") == key
                and _num(data.get("cover")) is not None
                and _num(data.get("epoch")) is not None):
            cover, epoch = float(data["cover"]), float(data["epoch"])
    except (OSError, ValueError, TypeError):
        pass
    hours = min(6.0, max(0.0, (now.timestamp() - epoch) / 3600.0))
    temp, snowfall = _num(current.get("temp")), _num(current.get("snowfall"))
    if hours > 0:
        if temp is None:
            cover *= max(0.0, 1 - 0.05 * hours)          # unknown air settles slowly
        elif temp <= 1 and snowfall is not None and snowfall > 0:
            cover = min(1.0, cover + 0.35 * hours)        # active snowfall settles
        elif temp <= 0 and isinstance(current.get("desc"), str) \
                and "snow" in current["desc"].lower():
            cover = min(1.0, cover + 0.15 * hours)
        elif temp > 2:
            cover = max(0.0, cover - (0.08 + 0.04 * min(8.0, temp - 2)) * hours)
    cover = min(1.0, max(0.0, cover))
    try:
        state_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                             dir=state_path.parent,
                                             prefix=".snow-cover.", delete=False)
        temporary = handle.name
        with handle:
            json.dump({"key": key, "cover": cover, "epoch": now.timestamp()}, handle)
        os.chmod(temporary, 0o600)
        os.replace(temporary, state_path)
    except OSError:
        pass
    return cover


def _is_green_season(now: datetime, weather: dict | None) -> bool:
    """Fresh-green art covers spring and summer; bare trees carry the rest."""
    lat = (weather or {}).get("latitude")
    if isinstance(lat, (int, float)) and not isinstance(lat, bool) and lat < 0:
        return now.month in (9, 10, 11, 12, 1, 2)
    return now.month in (3, 4, 5, 6, 7, 8)


def _select_art(source: Path, pack: dict, state, cover: float,
                now: datetime, weather: dict | None) -> tuple[Path, bool]:
    """Choose the authored art variant for this moment; the base is the fallback."""
    def usable(key):
        value = pack.get(key)
        return Path(value) if isinstance(value, str) and value and Path(value).is_file() else None

    if state is not None and state.sky_phase in ("nautical-twilight",
                                                 "astronomical-twilight", "night"):
        snowy = usable("snowForeground") is not None and cover >= SNOW_COVER_THRESHOLD
        night = (usable("snowNightForeground") if snowy else None) or usable("nightForeground")
        if night is not None:
            return night, True
        return Path(source), False
    spring = usable("springForeground")
    if spring is not None and _is_green_season(now, weather):
        return spring, False
    snowy = usable("snowForeground")
    if snowy is not None and cover >= SNOW_COVER_THRESHOLD:
        return snowy, False
    if state is not None and state.sun.elevation_deg >= MIDDAY_SUN_ELEVATION_DEG:
        midday = usable("middayForeground")
        if midday is not None:
            return midday, False
    return Path(source), False


def build_frames(source: Path, target: Path, size: tuple[int, int], count: int,
                 clock: datetime | None = None, weather: dict | None = None,
                 pack: dict | None = None,
                 snow_state: str | None = None) -> list[Path]:
    """Write independent fully-rendered frames into an empty generation directory."""
    if not 1 <= count <= 120:
        raise ValueError("frame count out of range")
    if min(size) < 1 or max(size) > 15360:
        raise ValueError("invalid canvas size")
    now = clock or datetime.now()
    pack = pack if isinstance(pack, dict) else {}
    state = _sky_state(now, weather)
    horizon = pack.get("horizon", DEFAULT_HORIZON)
    horizon = (float(horizon) if isinstance(horizon, (int, float))
               and math.isfinite(horizon) else DEFAULT_HORIZON)
    horizon = min(0.95, max(0.1, horizon))
    # Authored variant art (midday, settled snow, green season, night) wins over
    # the golden base when its condition holds; every choice falls back cleanly.
    cover = (_snow_cover(weather, now, path=snow_state)
             if (pack.get("snowForeground") or pack.get("snowNightForeground"))
             else 0.0)
    chosen, night_art = _select_art(Path(source), pack, state, cover, now, weather)
    base = _base_image(chosen, size, now, weather, night_art=night_art).convert("RGBA")
    if pack.get("celestial") == "dynamic":
        base = _draw_celestial(base, state, size, horizon, pack, weather)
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
