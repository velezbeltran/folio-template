.PHONY: test demo

test:
	python3 -m unittest -v
	python3 qa/smoke.py --socketpair
	python3 folio.py demo
	node qa/demo.cjs
	node qa/math.cjs

demo:
	python3 folio.py demo
	python3 print/build.py spanish --template dist/demo/spanish.pdf
