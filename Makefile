.PHONY: test demo
PYTHON ?= python3
export PYTHONPATH := $(CURDIR)/src

test:
	$(PYTHON) -m unittest discover -s tests -t . -v
	$(PYTHON) -m tests.integration.smoke --socketpair
	$(PYTHON) -m folio demo
	node tests/frontend/demo.cjs
	node tests/frontend/math.cjs

demo:
	$(PYTHON) -m folio demo
	$(PYTHON) -m folio book spanish --template --output dist/demo/spanish.pdf

.PHONY: smoke test-package
smoke:
	$(PYTHON) -m tests.integration.smoke

test-package:
	$(PYTHON) -m tests.integration.package
