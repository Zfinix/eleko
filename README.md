# Eleko

Eleko is a display typeface drawn from the marks people have written on cloth, walls and skin across southern Nigeria. The name comes from adire eleko, the Yoruba method of painting cassava starch onto cloth by hand before it goes into the indigo dye.

Every letter is one brush stroke that swells on the turn and thins on the run. Curls end in the same spiral, round counters keep a single seed dot, and crossbars run a little past where they should stop.

![Eleko cover](site/present/img/s-cover.jpg)
![Hanging tags set in Eleko](site/present/img/tags.jpg)
![The Eleko character set](site/present/img/s-glyphs.jpg)
![Indigo cloth printed with Eleko](site/present/img/cloth.jpg)

## Coverage

A variable weight axis from 300 to 800, with 505 glyphs:

- Google Fonts Latin Core
- Yoruba and Igbo dot-below letters (Ẹ ẹ Ọ ọ Ṣ ṣ Ị ị Ụ ụ) and Ṅ ṅ Ǹ ǹ Ḿ ḿ
- Hausa hooked letters (Ɓ ɓ Ɗ ɗ Ƙ ƙ Ƴ ƴ ʼ) and the Twi, Fante and Bambara letters Ɛ ɛ Ɔ ɔ Ɲ ɲ
- Extra European letters for Sami, Dutch, Maltese, Latvian and others (Ŋ ŋ Ʒ ʒ Ĳ ĳ Ŧ ŧ ſ)
- Full Vietnamese (Ơ ơ Ư ư ấ ầ ẩ ẫ ậ ợ)
- Mark positioning, so tone marks stack on dot-below letters: ẹ́ ọ̀ ụ́, and the dot on i and j drops under an accent
- Kerning for capitals, lowercase and punctuation

Eleko is made for headlines, signs and packaging, and works best from 48px up.

## Building

Eleko is a variable font with a weight axis from Light 300 to ExtraBold 800. The true sources are the brush drawings in `scripts/draw.py`. Each letter is a set of strokes along a centreline, and every weight sweeps the same centrelines with a different brush width, so the masters are compatible by construction.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
make build
```

- `scripts/draw.py` holds the brush drawings and sweeps each stroke at the Light, Regular and ExtraBold widths
- `scripts/vary.py` turns each stroke into one outline and fits all three masters on shared segment breaks
- `scripts/kern.py` measures letter profiles and writes kerning for each master
- `scripts/ufo.py` writes the three UFO masters and `sources/Eleko.designspace`, with anchors, accented composites and kerning groups
- `scripts/compile.py` converts the masters to TrueType curves together and builds `fonts/variable/Eleko[wght].ttf`

The designspace also builds with the Google Fonts toolchain: `make gftools` runs `gftools builder sources/config.yaml`. Check the result with `make test`, which runs Fontspector with the googlefonts profile.

## Pages

The site is live at https://eleko.chizi.app. Serve `site/` locally with any static server, for example `python3 -m http.server 8778 -d site`, and deploy it with `bunx wrangler deploy`.

- `index.html`: the home page, with the presentation renders, type tester, weight waterfall, glyph inspector and download
- `present/patterns.html` and `present/vectors.html`: the cloth and vector pattern sets
- `specimen.html`: adire specimen
- `accents.html` and `kern.html`: accent and kerning checks

The renders come from Blender with `presentation/render.py`, and the vector patterns from `presentation/patterns.py`.

## License

Eleko is licensed under the SIL Open Font License, Version 1.1. See [OFL.txt](OFL.txt). The FAQ is at https://openfontlicense.org.

## Author

Chiziaruhoma Ogbonda, 2026
