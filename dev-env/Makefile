IMAGE_NAME ?= arkhai
IMAGE_TAG  ?= dev-env
GIT_SUFFIX := $(shell git rev-parse --short=9 HEAD 2>/dev/null)
# Appended to the image's tag; the root Makefile's IMAGE_SUFFIX. A suffixed build
# is tagged per change alone: a commit tag would keep one image per validated commit.
IMAGE_SUFFIX ?=
FOUNDRY_VERSION := v1.5.1

build: build-images

build-images:
	docker build --platform=linux/amd64 --provenance=false --sbom=false -f Dockerfile --build-arg FOUNDRY_VERSION=${FOUNDRY_VERSION} -t $(IMAGE_NAME):$(IMAGE_TAG)$(IMAGE_SUFFIX) .
	$(if $(IMAGE_SUFFIX),,docker tag $(IMAGE_NAME):$(IMAGE_TAG) $(IMAGE_NAME):$(IMAGE_TAG)-$(GIT_SUFFIX))

deploy:
	-docker network create market
	docker run -d --rm --network market --name anvil -p 8545:8545 -e ANVIL_IP_ADDR=0.0.0.0 $(IMAGE_NAME):$(IMAGE_TAG)

# tests that the dev-env container is reachable and state was loaded. It should just dump a huge blob at you.
smoke:
	curl -s -X POST http://localhost:8545 -H "Content-Type: application/json" -d '{"jsonrpc":"2.0","method":"anvil_dumpState","params":[],"id":1}'