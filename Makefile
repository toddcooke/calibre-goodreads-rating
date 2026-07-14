CALIBRE_CUSTOMIZE = /Applications/calibre.app/Contents/MacOS/calibre-customize
CALIBRE_DEBUG = /Applications/calibre.app/Contents/MacOS/calibre-debug

.PHONY: test install smoke

test:
	python3 -m unittest discover -s tests -v

install:
	$(CALIBRE_CUSTOMIZE) -b goodreads_rating

smoke:
	$(CALIBRE_DEBUG) -e scripts/smoke_test.py
