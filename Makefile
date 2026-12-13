.PHONY: test demo

test:
	python3 -m unittest -v
	python3 qa/smoke.py --socketpair
	python3 folio.py book least-squares --template
	python3 folio.py book spanish --template
	python3 folio.py demo
	node qa/demo.cjs

demo:
	python3 folio.py check least-squares --template
	python3 folio.py check spanish --template
	python3 print/build.py least-squares --template dist/demo/least-squares.pdf
	python3 print/build.py spanish --template dist/demo/spanish.pdf
	python3 folio.py demo
