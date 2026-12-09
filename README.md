# Akwa Display

Akwa is a display typeface drawn from Nsibidi marks and adire cloth. Akwa means cloth in Igbo.

Every letter is one brush stroke that swells on the turn and thins on the run. Curls end in the same spiral, and round counters keep a single seed dot, like the centre of an oniko ring.

![Akwa cover](site/present/img/s-cover.jpg)
![Hanging tags set in Akwa](site/present/img/tags.jpg)
![The full character set](site/present/img/s-glyphs.jpg)
![Indigo cloth printed with Akwa](site/present/img/cloth.jpg)

## Character set

77 glyphs in one weight: A to Z, a to z, 0 to 9, `& @ ! ? . , : ; ' ’ " - ( ) /`.

Best from 48px up. Nigerian diacritics (ẹ ọ ṣ ụ ị ń) and kerning are not drawn yet.

## Build the font

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/draw.py
.venv/bin/python scripts/build.py
cp build/AkwaDisplay-Bold.otf site/fonts/
```

`scripts/draw.py` sweeps a tapered brush along each letter's centreline and unions the strokes with skia-pathops. `scripts/build.py` turns the outlines into a CFF OpenType font with fontTools.

## Pages

Serve `site/` with any static server, for example `python3 -m http.server 8778 -d site`.

- `demo.html`: type tester, size waterfall and glyph inspector
- `specimen.html`: adire specimen with eleko, oniko and alabere patterns
- `present/`: the brand presentation

## Presentation renders

The six 3D scenes are rendered headless with Blender 5.1. The printed artwork comes from `site/present/art.html`, captured at 3x into `presentation/art/`.

```sh
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P presentation/render.py -- tags final
```

Scenes: `tags`, `boxes`, `tape`, `flatlay`, `posters`, `cloth`. Renders land in `presentation/renders/`.

## Author

Chiziaruhoma Ogbonda, 2026
