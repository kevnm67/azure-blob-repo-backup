# `make gates` is what CI runs: lint and tests. Integration tests need azcopy and AZURITE_BLOB_ENDPOINT.
.PHONY: gates deps lint test

gates: deps lint test

deps:
	./scripts/ci/install_deps.sh

lint:
	./scripts/ci/run_lint.sh

test:
	./scripts/ci/run_tests.sh
