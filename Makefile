PY ?= .venv/bin/python

build: fonts/ttf/Eleko-Regular.ttf

sources/Eleko-Regular.ufo: scripts/draw.py scripts/fit.py scripts/kern.py scripts/ufo.py sources/glyphset.nam
	$(PY) scripts/draw.py
	$(PY) scripts/ufo.py

fonts/ttf/Eleko-Regular.ttf: sources/Eleko-Regular.ufo scripts/compile.py
	$(PY) scripts/compile.py
	cp fonts/ttf/Eleko-Regular.ttf site/fonts/

gftools:
	gftools builder sources/config.yaml

test:
	fontspector --profile googlefonts fonts/ttf/Eleko-Regular.ttf

.PHONY: build gftools test
