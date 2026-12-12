PY ?= .venv/bin/python

build: fonts/variable/Eleko[wght].ttf

build/masters.json: scripts/draw.py scripts/vary.py
	$(PY) scripts/draw.py

sources/Eleko.designspace: build/masters.json scripts/kern.py scripts/ufo.py sources/glyphset.nam
	$(PY) scripts/ufo.py

fonts/variable/Eleko[wght].ttf: sources/Eleko.designspace scripts/compile.py
	$(PY) scripts/compile.py
	cp "fonts/variable/Eleko[wght].ttf" site/fonts/Eleko.ttf
	mkdir -p site/download
	rm -f site/download/Eleko.zip
	zip -j -q site/download/Eleko.zip "fonts/variable/Eleko[wght].ttf" OFL.txt

gftools:
	gftools builder sources/config.yaml

test:
	fontspector --profile googlefonts "fonts/variable/Eleko[wght].ttf"

.PHONY: build gftools test
