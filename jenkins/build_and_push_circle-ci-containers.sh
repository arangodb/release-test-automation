#!/bin/bash -x
BASE_IMAGE="${3:-}"
if ! [[ "${BASE_IMAGE}" =~ ^[^@[:space:]]+@sha256:[0-9a-f]{64}$ ]]; then
    echo "usage: $0 <test image> <tag> <base image>@sha256:<digest>" >&2
    echo "the base of the tar-oskarnew image, the build image of the arangodb version under test, must be pinned by digest" >&2
    exit 1
fi
. ./jenkins/common/detect_podman.sh

ARCH="-$(uname -m)"

if test "${ARCH}" == "-x86_64"; then
    ARCH="-amd64"
else
    ARCH="-arm64v8"
fi

BASE_URL=$(echo "${1}" |sed 's;/test-ubuntu;;')

DOCKER_TAR_TAG="${BASE_URL}/release-test-automation-tar-oskarnew:${2}"
$DOCKER build --build-arg BASE_IMAGE="${BASE_IMAGE}" containers/docker_tar_oskarnew${ARCH} -t $DOCKER_TAR_TAG${ARCH} || exit
$DOCKER push $DOCKER_TAR_TAG${ARCH} || exit
