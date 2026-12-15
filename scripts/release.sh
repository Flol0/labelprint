#!/bin/sh
# Build the multi-arch image (amd64 + arm64) and push it.
#   IMAGE=docker.io/<user>/labelprint scripts/release.sh            -> :<version> and :latest
# Needs: docker buildx and QEMU for arm64 on an x86 host, once per host:
#   docker run --privileged --rm tonistiigi/binfmt --install arm64
# and `docker login` for the registry.
set -eu
cd "$(dirname "$0")/.."
: "${IMAGE:?set IMAGE, e.g. IMAGE=docker.io/yourname/labelprint}"
VERSION=$(python3 -c 'import re;print(re.search(r"__version__ = \"(.+?)\"", open("labelprint/__init__.py").read())[1])')
PLATFORMS=${PLATFORMS:-linux/amd64,linux/arm64}

docker build --target test -t labelprint:test .          # tests must pass first
docker buildx inspect labelprint-builder >/dev/null 2>&1 || docker buildx create --name labelprint-builder --driver docker-container >/dev/null
docker buildx build --builder labelprint-builder --platform "$PLATFORMS" --target runtime \
  --build-arg VERSION="$VERSION" -t "$IMAGE:$VERSION" -t "$IMAGE:latest" --push .
echo "pushed $IMAGE:$VERSION and :latest ($PLATFORMS)"
