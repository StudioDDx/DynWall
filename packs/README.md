# Local landscape packs

Woodland River is an original 2560×1440 illustrated foreground authored locally
with Pillow. It includes layered hills, a river meadow, a pine grove, and an open
canopy oak. The sky is transparent so the production native sky animates behind
it. No artwork downloads or model keys were used. Trees and shrubs come from
painted RGBA sprites in [woodland-src](woodland-src/) when present
(`pine-tall`, `pine-medium`, `pine-young`, `oak-full`, `treeline-band`,
`rhododendron`, `grass-clump`, each `<name>.png`, transparent background,
matching the names in the generator); each missing sprite falls back to the
procedural drawing so the pack always rebuilds. Rebuild it with:

```sh
/usr/bin/python3 packs/author_woodland.py
```

A pack is a directory, or a ZIP archive with these files at its root (one enclosing
folder is also accepted):

```text
manifest.json
foreground.png
```

```json
{
  "schemaVersion": 1,
  "id": "my-landscape",
  "name": "My landscape",
  "horizon": 0.72,
  "foreground": "foreground.png",
  "author": "Local artist",
  "license": "Your artwork license"
}
```

The machine-readable contract is [manifest.schema.json](manifest.schema.json).
All five fields above `author` are required; `author`, `license`, `description`
and an editor's `$schema` string are optional. Unknown fields, invalid metadata,
and duplicate JSON keys are rejected rather than silently losing information.
`schemaVersion` is version `1` (`1.0` is equivalent under JSON Schema and is
canonicalized to integer `1` on import; booleans and strings are invalid). The
foreground must be a static PNG. Paths may
include subfolders and use `/` separators; `.`, `..` and empty path components
are invalid. The importer verifies the image bytes and file limits in addition
to the JSON structure.

To create a scene, author `foreground.png` and this manifest, then select
**Custom landscapes → Import folder** or **Import ZIP** in Settings. Importing
selects the pack in the current settings form; **Save** applies that selection to
the live wallpaper. Preview can show it before saving. There is no separate
"Create scene" importer: the generated `scene.json` cache and a landscape-pack
manifest are different formats. A v1 pack does
not define its own sky, particles, shaders, animation frames or weather physics;
those continue to come from the renderer. Unsupported fields must not be used to
imply capabilities the importer cannot render.

The horizon is a fraction measured downward from the top of the image. It must be
between 0.1 and 0.95. Transparent PNG cutouts preserve branches and treetops above
the horizon. Importing an opaque photograph automatically makes the area above
its marked horizon transparent; use an alpha cutout for an irregular skyline.
Images are stretched across the panoramic desktop, matching built-in scenes.

Import uses the native settings controls and copies validated assets into
`$XDG_DATA_HOME/dynwall/packs/<id>` (default `~/.local/share/dynwall/packs`). Existing
ids are never overwritten. Export produces a ZIP archive, regardless of the
chosen filename extension. Optional author, license, and description metadata
survive import/export. Built-in packs are read-only application assets; imported
copies have private file permissions.

Manifests are limited to 16 KiB; PNGs to 32 MiB, 8192 pixels per side and 32 million
pixels total. Archives contain at most sixteen entries and 32 MiB plus manifest
space when expanded. Absolute paths, parent traversal, symlinks, corrupt images,
and unsupported manifests are rejected before publication. Missing or invalid
packs are omitted from the settings catalog and renderers retain built-in terrain.

## Layered packs (optional, backwards compatible)

A v1 manifest may additionally specify `"layers"` as exactly four distinct
relative RGBA PNG paths in far-to-near order. All images must have the same
pixel dimensions as `foreground.png`. The layers replace the single foreground
only in the native animated renderer; static Pillow fallback uses the supplied
composite `foreground.png`. PNGs are individually limited to 32 MiB; combined
artwork is limited to 96 MiB. Existing one-image packs work unchanged.

The native renderer places three independent transparent GPU valley-fog passes
between the four foreground layers. The noise field uses virtual desktop
coordinates, animated wind flow and live TopWeather precipitation/cloud cover.
The existing mist customization controls its strength. An absent or invalid
set of layers safely falls back to the composite image.

Layer assets are retained on folder/ZIP import and export. The file count remains
at most sixteen entries (manifest, composite, variant art, sprites, depth images).

A v1 manifest may also declare a **full-scene** pack: `"scene": "full"` marks
the foreground as the complete composition (painted sky included), rendered
through the cinematic slideshow path with ambient day/twilight/night grading
and two moving valley-fog layers. Full-scene packs may additionally set
`"celestial": "dynamic"`: the artwork then contains no baked sun or moon, and
the renderer composites both at topocentric ephemeris positions — the sun
visible only while above the horizon and within the painted panorama sector
(facing WSW, with the foreground tree on the left edge treated as occluding),
the moon in its real phase with the lit side following waxing and waning.
Optional assets: `"nightForeground"` (a static PNG with the same
pixel dimensions, selected once the sun is below nautical twilight) and
`"sunSprite"`/`"moonSprite"` (square transparent PNGs with the disc at about
one third of the canvas; the moon sprite must be a full disc — the renderer
carves the terminator). All pack asset paths must remain distinct, and the
night art is only dimmed for observed cloud cover, never re-graded.

Full-scene packs also accept aligned day-art variants, each a static PNG with
the same pixel dimensions as the foreground: `"middayForeground"` (selected
when the sun stands at 25° or higher), `"springForeground"` (fresh-green art
covering spring and summer, flipped for the southern hemisphere),
`"snowForeground"` and `"snowNightForeground"` (settled-snow art, swapped in
once the renderer's artistic snow-cover history crosses its threshold — the
night snow variant requires the day one, so the pair swaps together). Heavy
overcast (85%+ cloud cover) hides the composited sun, and 92%+ hides the moon.

Example:

```json
{
  "schemaVersion": 1,
  "id": "smokies-winter",
  "name": "Smoky Mountains — Living Winter",
  "horizon": 0.72,
  "foreground": "foreground.png",
  "layers": ["layers/mountains-far.png", "layers/mountains-mid.png",
             "layers/forest-near.png", "layers/creek-meadow.png"]
}
```

## Authoring a full-scene pack

There are two kinds of pack. A **cutout pack** (like Woodland River, above) is
a transparent foreground composited over the renderer's procedural sky. A
**full-scene pack** is a complete painted composition (sky included) that the
cinematic renderer grades by real sun position, weather and season. This
section documents every asset a full-scene pack can carry and how to create
each one with an image generator.

### Core rules (all artwork)

- **Never paint a sun or moon disc into the sky** of any day or night variant.
  The renderer composites both from ephemeris positions in the correct phase;
  a baked disc produces two suns. Image generators love adding suns — repeat
  the exclusion in your prompt.
- **Never paint falling snow, rain or particles.** Precipitation and snow
  cover are dynamic layers. The snow *variants* below show only what has
  already settled.
- All day/night variant PNGs must share identical pixel dimensions; 16:9
  around 1672×941 works well. Sprites are square. One generator, one
  reference image and one style for the whole asset set keeps the variants
  consistent; generate the golden base first, then produce every variant as an
  *edit of that same file*.
- `horizon` is the fraction of image height where the farthest ridgeline meets
  the sky (for example 0.30). It anchors celestial placement, so measure it
  on the golden base.
- The painted panorama is treated as facing west-southwest: the composited
  sun rises into view from the early afternoon, sets at the right horizon,
  and the foreground tree framing the left edge occludes bodies behind it.

### Asset reference

| # | Asset | Manifest field | Selected when | Must contain |
|---|-------|----------------|---------------|--------------|
| 1 | Golden day base | `foreground` | default daylight (golden-hour light) | full composition, leafless or seasonal trees, **no disc, no snow** |
| 2 | Midday variant | `middayForeground` | sun at 25° elevation or higher | same scene in neutral midday light, no disc |
| 3 | Night variant | `nightForeground` | sun below nautical twilight | same scene at night, stars fine, **no moon** |
| 4 | Settled-snow day | `snowForeground` | artistic snow cover ≥ threshold | thin settled blanket, no falling snow, no disc |
| 5 | Settled-snow night | `snowNightForeground` | snow cover at night | settled snow, stars, no moon (requires asset 4) |
| 6 | Green season variant | `springForeground` | Mar–Aug north of the equator (flipped south) | fresh green foliage, wildflowers, no snow, no disc |
| 7 | Sun sprite | `sunSprite` | sun above horizon, in sector, overcast < 85% | square RGBA, warm disc ≈ ⅓ canvas with halo, transparent background |
| 8 | Moon sprite | `moonSprite` | moon above horizon, lit, overcast < 92% | square RGBA, **full** pale disc ≈ ⅓ canvas with halo |

Assets 2–8 are optional; every one falls back cleanly (the golden base, the
authored night art, or procedural sprites). The moon sprite must be a full
disc — the renderer carves the real terminator (crescent, quarter, gibbous)
from the observed phase and flips the lit side as the moon waxes and wanes.

### Creation instructions (image-generator prompts)

Generate the **golden day base** first, then edit it into each variant. Attach
the base (or its latest variant) as the reference for every edit.

**1. Golden day base** — describe your own scene; the structural essentials:

```text
A painterly panoramic mountain landscape, elevated hillside viewpoint
looking across a deep valley: [your scene — ridges, cabin, trees, fence].
Warm golden-hour light from the right horizon, sky grading from warm orange
at the horizon through lavender to blue-violet at the top. NO sun or moon
disc anywhere. Soft fog bands in the valley floors. 16:9, no text,
no watermark.
```

**2. Midday variant** (edit of the golden base):

```text
Edit this painting into a calm midday version of the same scene: neutral
soft white daylight from high above, gentle blue sky with light scattered
clouds, no sun disc, same composition and trees. No snow. 16:9, no text,
no watermark.
```

**3. Night variant** (edit of the golden base):

```text
Edit this painting into a moonless deep-night version of the same scene:
sky nearly black at the top grading through deep indigo to a faint cold
blue-violet at the horizon; delicate small stars near the top (none in the
valley); ridgelines as cold blue-gray silhouettes; valley fog glowing faint
pale blue; cabin windows glowing warm amber. NO moon, no snow. Same
composition and camera position. 16:9, no text, no watermark.
```

**4–5. Settled-snow pair** (edits of assets 1 and 3):

```text
Edit this painting: add a complete but thin fresh blanket of natural snow
accumulation ONLY — ground, grass, rocks, fence rails, cabin roof and
chimney, light dusting on branches and evergreen boughs. NO falling snow or
snowflakes in the air, no drifts, no blizzard — only what has already
settled. Keep everything else identical: composition, light direction, fog
and sky. [for the night variant also: keep the star field, no moon.]
16:9, no text, no watermark.
```

**6. Green season variant** (edit of the golden base):

```text
Edit this painting into a late-spring version of the exact same scene: the
bare deciduous trees now carry fresh light-green leaves; ground is lush
green grass with a few scattered wildflowers; evergreens unchanged; same
cabin, fence, ridgelines, camera position, light direction and valley fog.
No snow, no autumn colors. 16:9, no text, no watermark.
```

**7. Sun sprite** (standalone generation, matching the base's palette):

```text
A painterly sun sprite for compositing into a landscape painting: a single
warm sun disc with a soft luminous halo, painted in the same style and
palette as the attached painting (soft painterly edges, not photographic).
Centered on a fully transparent background, the disc about one third of the
square canvas, halo fading smoothly to zero at the edges. White-yellow core,
warm amber-to-orange glow. No landscape, no clouds, no text, no watermark.
Square 1:1, PNG with transparency.
```

**8. Moon sprite** (standalone generation):

```text
A painterly full-moon sprite for compositing into a landscape painting: a
single pale silver-white full moon disc with subtle gray-blue mare shading
and a soft cool halo, matching the attached painting's style. Centered on a
fully transparent background, the disc about one third of the square canvas,
halo fading smoothly to zero at the edges. No landscape, no stars, no text,
no watermark. Square 1:1, PNG with transparency.
```

### Full manifest example

```json
{
  "schemaVersion": 1,
  "id": "winter-cinematic",
  "name": "Smoky Mountains — Winter",
  "horizon": 0.30,
  "scene": "full",
  "celestial": "dynamic",
  "foreground": "foreground.png",
  "middayForeground": "midday.png",
  "nightForeground": "night.png",
  "snowForeground": "snow.png",
  "snowNightForeground": "snow-night.png",
  "springForeground": "spring.png",
  "sunSprite": "sprites/sun.png",
  "moonSprite": "sprites/moon.png",
  "author": "Your name",
  "license": "Your artwork license",
  "description": "Painterly full-scene pack; dynamic sun, phase-correct moon, weather-driven variants."
}
```

Import the folder (or a ZIP with all listed files), then select the pack in
Settings → Landscape and run `systemctl --user start dynwall.service`. The
service validates every asset on each refresh; a missing or unreadable variant
silently falls back to the base art.
