# Eleko

Eleko is a display typeface drawn from the marks people have written on cloth, walls and skin across southern Nigeria. The name comes from adire eleko, the Yoruba method of painting cassava starch onto cloth by hand before it goes into the indigo dye.

Every letter is one brush stroke that swells on the turn and thins on the run. Curls end in the same spiral, round counters keep a single seed dot, and crossbars run a little past where they should stop.

![Eleko cover](site/present/img/s-cover.jpg)
![Hanging tags set in Eleko](site/present/img/tags.jpg)
![The Eleko character set](site/present/img/s-glyphs.jpg)
![Indigo cloth printed with Eleko](site/present/img/cloth.jpg)

## Coverage

One style, Regular, with 424 glyphs:

- Google Fonts Latin Core
- Yoruba and Igbo dot-below letters (Ẹ ẹ Ọ ọ Ṣ ṣ Ị ị Ụ ụ) and Ṅ ṅ Ǹ ǹ Ḿ ḿ
- Hausa hooked letters (Ɓ ɓ Ɗ ɗ Ƙ ƙ Ƴ ƴ ʼ) and the Twi, Fante and Bambara letters Ɛ ɛ Ɔ ɔ Ɲ ɲ
- Extra European letters for Sami, Dutch, Maltese, Latvian and others (Ŋ ŋ Ʒ ʒ Ĳ ĳ Ŧ ŧ ſ)
- Mark positioning, so tone marks stack on dot-below letters: ẹ́ ọ̀ ụ́, and the dot on i and j drops under an accent
- Kerning for capitals, lowercase and punctuation

Eleko is made for headlines, signs and packaging, and works best from 48px up. It passes the Fontspector googlefonts profile apart from the checks listed under Building.

## Building

The true sources are the brush drawings in `scripts/draw.py`. The build turns them into a UFO in `sources/`, then compiles the TTF in `fonts/ttf/`.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
make build
```

- `scripts/draw.py` sweeps a tapered brush along each letter's centreline and unions the strokes with skia-pathops
- `scripts/fit.py` fits clean cubic curves to the swept outlines
- `scripts/kern.py` measures letter profiles and writes kerning
- `scripts/ufo.py` writes `sources/Eleko-Regular.ufo` with anchors, accented composites and kerning groups
- `scripts/compile.py` builds `fonts/ttf/Eleko-Regular.ttf` from the UFO

The UFO also builds with the Google Fonts toolchain: `make gftools` runs `gftools builder sources/config.yaml`. Check the result with `make test`, which runs Fontspector with the googlefonts profile. Four results are expected outside the google/fonts repo: the directory name check (it wants `ofl/eleko/`), unreachable subsetting (it needs the METADATA.pb that Google Fonts writes), the vendor ID `NONE`, and contour counts that differ from reference fonts because of the brush design.

## Pages

Serve `site/` with any static server, for example `python3 -m http.server 8778 -d site`.

- `demo.html`: type tester, size waterfall and glyph inspector
- `specimen.html`: adire specimen
- `accents.html` and `kern.html`: accent and kerning checks
- `present/`: the brand presentation, rendered with Blender from `presentation/render.py`

## License

Eleko is licensed under the SIL Open Font License, Version 1.1. See [OFL.txt](OFL.txt). The FAQ is at https://openfontlicense.org.

## Author

Chiziaruhoma Ogbonda, 2026
