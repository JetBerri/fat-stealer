.PHONY: check test e2e

check:
	ruff format --check .
	ruff check .

test:
	python3 tests/test_malware.py

e2e:
	python3 tests/e2e.py