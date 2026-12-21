.PHONY: test demo lint

test:
	python3 -m unittest discover -s tests -v

demo:
	python3 demo.py

lint:
	ruff check src tests demo.py
