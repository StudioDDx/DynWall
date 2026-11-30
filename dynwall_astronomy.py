"""Astronomical sun/moon state for independently composited celestial sprites.

Two providers share one contract:

* :func:`get_sky_state` uses PyEphem (python3-ephem) for accurate topocentric
  positions and lunar phase. It never invents a moon phase if PyEphem is missing;
  it raises :class:`RuntimeError` instead.
* :func:`approximate_sky_state` is a self-contained low-precision fallback used
  for visual lighting. It is a first-order model (no lunar parallax, inclination
  or perturbations) and is explicitly NOT an ephemeris.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math

_J2000 = datetime(2000, 1, 1, 12, tzinfo=timezone.utc)
_NEW_MOON_EPOCH = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)
_SYNODIC_MONTH_DAYS = 29.530588853
_OBLIQUITY_DEG = 23.4392911
_SUN_DIAMETER_DEG = 0.533
_MOON_DIAMETER_DEG = 0.518


@dataclass(frozen=True)
class BodyState:
    azimuth_deg: float
    elevation_deg: float
    visible: bool
    angular_diameter_deg: float


@dataclass(frozen=True)
class MoonState(BodyState):
    illuminated_fraction: float
    waxing: bool
    phase_angle_deg: float


@dataclass(frozen=True)
class SkyState:
    sun: BodyState
    moon: MoonState
    sky_phase: str


def _deg(angle) -> float:
    return math.degrees(float(angle))


def _validate_coordinates(latitude: float, longitude: float) -> tuple[float, float]:
    if any(isinstance(v, bool) or not isinstance(v, (float, int))
           or not math.isfinite(v) for v in (latitude, longitude)):
        raise ValueError("latitude and longitude must be finite numbers")
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("latitude/longitude outside WGS84 bounds")
    return float(latitude), float(longitude)


def _utc_when(when: datetime | None) -> datetime:
    value = datetime.now(timezone.utc) if when is None else when
    if value.tzinfo is None:
        raise ValueError("when must be timezone-aware")
    return value.astimezone(timezone.utc)


def _sky_phase(sun_elevation: float) -> str:
    if sun_elevation >= -0.833:
        return "day"
    if sun_elevation >= -6:
        return "civil-twilight"
    if sun_elevation >= -12:
        return "nautical-twilight"
    if sun_elevation >= -18:
        return "astronomical-twilight"
    return "night"


def _celestial_frame(utc: datetime) -> tuple[float, float, float, float]:
    """Low-precision solar ecliptic/equatorial frame and Greenwich sidereal time.

    Returns ``(ecliptic_longitude_deg, declination_deg, right_ascension_deg,
    greenwich_mean_sidereal_time_deg)`` using the NOAA low-precision model.
    """
    days = (utc - _J2000).total_seconds() / 86400.0
    mean_longitude = (280.46646 + 0.98564736 * days) % 360
    mean_anomaly = (357.52911 + 0.98560028 * days) % 360
    anomaly = math.radians(mean_anomaly)
    ecliptic_longitude = (mean_longitude + 1.914666 * math.sin(anomaly)
                          + 0.019994 * math.sin(2 * anomaly)) % 360
    obliquity = math.radians(_OBLIQUITY_DEG - 0.00000036 * days)
    longitude = math.radians(ecliptic_longitude)
    declination = math.degrees(math.asin(math.sin(obliquity) * math.sin(longitude)))
    right_ascension = math.degrees(math.atan2(
        math.cos(obliquity) * math.sin(longitude),
        math.cos(longitude))) % 360
    gmst = (280.46061837 + 360.98564736629 * days) % 360
    return ecliptic_longitude, declination, right_ascension, gmst


def _horizontal(declination_deg: float, right_ascension_deg: float,
                gmst_deg: float, latitude: float, longitude: float) -> tuple[float, float]:
    """Convert an equatorial position to topocentric altitude and azimuth."""
    lat = math.radians(latitude)
    dec = math.radians(declination_deg)
    local_sidereal = (gmst_deg + longitude) % 360
    hour_angle = math.radians((local_sidereal - right_ascension_deg) % 360)
    if hour_angle > math.pi:
        hour_angle -= 2 * math.pi
    elevation = math.degrees(math.asin(
        math.sin(lat) * math.sin(dec)
        + math.cos(lat) * math.cos(dec) * math.cos(hour_angle)))
    # Azimuth measured from south, positive westward, then re-based to north.
    azimuth = math.degrees(math.atan2(
        math.sin(hour_angle),
        math.cos(hour_angle) * math.sin(lat) - math.tan(dec) * math.cos(lat)))
    return elevation, (azimuth + 180) % 360


def approximate_sky_state(latitude: float, longitude: float,
                          when: datetime | None = None) -> SkyState:
    """First-order sun/moon state without PyEphem, for visual lighting only."""
    latitude, longitude = _validate_coordinates(latitude, longitude)
    utc = _utc_when(when)

    ecliptic_longitude, sun_dec, sun_ra, gmst = _celestial_frame(utc)
    sun_elevation, sun_azimuth = _horizontal(sun_dec, sun_ra, gmst, latitude, longitude)

    days = (utc - _NEW_MOON_EPOCH).total_seconds() / 86400.0
    age = days % _SYNODIC_MONTH_DAYS
    phase_angle = (age / _SYNODIC_MONTH_DAYS) * 360.0
    illuminated = min(1.0, max(0.0, (1.0 - math.cos(math.radians(phase_angle))) / 2.0))

    # Moon ecliptic longitude lags the sun by the phase angle; the 5.14 degree
    # orbital inclination and parallax are omitted, so elevation is approximate.
    moon_longitude = math.radians((ecliptic_longitude + phase_angle) % 360)
    obliquity = math.radians(_OBLIQUITY_DEG)
    moon_dec = math.degrees(math.asin(math.sin(obliquity) * math.sin(moon_longitude)))
    moon_ra = math.degrees(math.atan2(
        math.cos(obliquity) * math.sin(moon_longitude),
        math.cos(moon_longitude))) % 360
    moon_elevation, moon_azimuth = _horizontal(moon_dec, moon_ra, gmst, latitude, longitude)

    return SkyState(
        sun=BodyState(
            azimuth_deg=sun_azimuth,
            elevation_deg=sun_elevation,
            visible=sun_elevation > -0.833,
            angular_diameter_deg=_SUN_DIAMETER_DEG,
        ),
        moon=MoonState(
            azimuth_deg=moon_azimuth,
            elevation_deg=moon_elevation,
            visible=moon_elevation > -0.3,
            angular_diameter_deg=_MOON_DIAMETER_DEG,
            illuminated_fraction=illuminated,
            waxing=phase_angle < 180,
            phase_angle_deg=phase_angle,
        ),
        sky_phase=_sky_phase(sun_elevation),
    )


def get_sky_state(latitude: float, longitude: float,
                  when: datetime | None = None) -> SkyState:
    latitude, longitude = _validate_coordinates(latitude, longitude)
    try:
        import ephem
    except ImportError as exc:
        raise RuntimeError("Install python3-ephem for accurate sun and moon data") from exc

    when = _utc_when(when)
    observer = ephem.Observer()
    observer.lat = str(latitude)
    observer.lon = str(longitude)
    observer.pressure = 0  # geometric horizon without local refraction assumptions
    observer.date = when
    sun = ephem.Sun(observer)
    moon = ephem.Moon(observer)
    sun_elevation = _deg(sun.alt)
    moon_elevation = _deg(moon.alt)

    # Lunar phase angle calculated from the geocentric ecliptic longitudes.
    # Phase difference 0 = new, 180 = full, 360 = next new.
    sun_ecliptic = ephem.Ecliptic(sun)
    moon_ecliptic = ephem.Ecliptic(moon)
    phase_angle = (_deg(moon_ecliptic.lon) - _deg(sun_ecliptic.lon)) % 360
    illuminated = min(1.0, max(0.0, float(moon.phase) / 100))

    return SkyState(
        sun=BodyState(
            azimuth_deg=_deg(sun.az),
            elevation_deg=sun_elevation,
            visible=sun_elevation > -0.833,
            angular_diameter_deg=float(sun.size) / 3600,
        ),
        moon=MoonState(
            azimuth_deg=_deg(moon.az),
            elevation_deg=moon_elevation,
            visible=moon_elevation > -0.3,
            angular_diameter_deg=float(moon.size) / 3600,
            illuminated_fraction=illuminated,
            waxing=phase_angle < 180,
            phase_angle_deg=phase_angle,
        ),
        sky_phase=_sky_phase(sun_elevation),
    )
