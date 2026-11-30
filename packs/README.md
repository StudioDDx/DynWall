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
"Create scene" importer: the generated `scene.json` cache, an AI art-direction
JSON spec, and a landscape-pack manifest are different formats. A v1 pack does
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
