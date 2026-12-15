#!/bin/bash
. ./jenkins/common/detect_podman.sh
DOCKER_NAMESPACE="$(echo "${DOCKER_CONTAINER}" |sed -e "s;:.*;;" -e "s;test-ubuntu;release-test-automation-tar-oskarnew;")"
DOCKER_TAG=":$(echo "${DOCKER_CONTAINER}" |sed "s;.*:;;")"
DOCKER_CONTAINER="$(echo "${DOCKER_CONTAINER}" |sed "s;test-ubuntu;release-test-automation-tar-oskarnew;")"

DOCKER_SUFFIX=tar-oskarnew
ALLURE_DIR="$(pwd)/allure-results"
if test -n "$WORKSPACE"; then
    ALLURE_DIR="${WORKSPACE}/allure-results"
fi
if test ! -d "${ALLURE_DIR}"; then 
    mkdir -p "${ALLURE_DIR}"
fi

cat /proc/sys/kernel/core_pattern
ARCH="-$(uname -m)"

if test "${ARCH}" == "-x86_64"; then
    ARCH="-amd64"
else
    ARCH="-arm64v8"
fi

if test -z "${WORK}"; then
    WORK="/work"
fi

RTA_ARGS=()   # defaults derived from the environment
CLI_ARGS=()   # caller-supplied arguments - passed last, so they override the defaults
while [[ $# -gt 0 ]]; do
    case $1 in
        --old-version)
            shift
            OLD_VERSION="$1"
            shift
            ;;
        --new-version)
            shift
            NEW_VERSION="$1"
            shift
            ;;
        --checkdata|--run-upgrade|--no-*)
            CLI_ARGS+=("$1")
            shift
            ;;
        --*)
            # option with value(s): consume everything up to the next --option
            CLI_ARGS+=("$1")
            shift
            while [[ $# -gt 0 && $1 != --* ]]; do
                CLI_ARGS+=("$1")
                shift
            done
            ;;
        *)
            echo "Unknown option $1"
            exit 1
            ;;
    esac
done


# the ArangoDB source build next to this checkout, unless the caller names it
SRC_VER="${SRC_VER:-$(sed -e "s;-devel;;" "$(pwd)/../ArangoDB/ARANGO-VERSION")-src}"

# an UPGRADE_MATRIX given by the caller takes precedence
if test -z "${UPGRADE_MATRIX}" -a -n "${FROM_VERSION}" -a -n "${TO_VERSION}"; then
    IFS=';' read -r -a FROM <<< "${FROM_VERSION}"
    IFS=';' read -r -a TO <<< "${TO_VERSION}"
    for from_ver in "${FROM[@]}"; do
        for to_ver in "${TO[@]}"; do
            if [ -n "${UPGRADE_MATRIX}" ]; then
                UPGRADE_MATRIX="${UPGRADE_MATRIX};"
            fi
            if [ "${from_ver}" == "source" ]; then
                from_ver="${SRC_VER}"
            fi
            if [ "${to_ver}" == "source" ]; then
                to_ver="${SRC_VER}"
            fi
            UPGRADE_MATRIX="${UPGRADE_MATRIX}${from_ver}:${to_ver}"
        done
    done
fi

VERSION=$(cat VERSION.json)
git status
GIT_VERSION=$(git rev-parse --verify HEAD |sed ':a;N;$!ba;s/\n/ /g')
if test -z "$GIT_VERSION"; then
    GIT_VERSION=$VERSION
fi
if test -z "$OLD_VERSION"; then
    OLD_VERSION=3.11.14
fi
if test -z "$NEW_VERSION"; then
    NEW_VERSION="${SRC_VER}"
fi
if test -z "${PACKAGE_CACHE}"; then
    PACKAGE_CACHE="$(pwd)/package_cache/"
fi

if test -n "$FORCE" -o "$TEST_BRANCH" != 'main'; then
  RTA_ARGS+=(--force)
fi

if test -z "$UPGRADE_MATRIX"; then
    UPGRADE_MATRIX="${OLD_VERSION}:${NEW_VERSION}"
fi

if test -n "$SOURCE"; then
    RTA_ARGS+=(--other-source "$SOURCE")
else
    RTA_ARGS+=(--remote-host 172.17.4.0)
fi
if test "${RUN_TEST:-true}" != "false"; then
    RTA_ARGS+=(--run-test)
else
    RTA_ARGS+=(--no-run-test)
fi
if test "${RUN_UPGRADE:-true}" != "false"; then
    RTA_ARGS+=(--run-upgrade)
else
    RTA_ARGS+=(--no-run-upgrade)
fi
if test -z "${RTA_EDITION}"; then
    RTA_EDITION='C'
fi
IFS=',' read -r -a EDITION_ARR <<< "${RTA_EDITION}"
for one_edition in "${EDITION_ARR[@]}"; do
    RTA_ARGS+=(--edition "${one_edition}")
done

. ./jenkins/common/setup_docker.sh

. ./jenkins/common/set_max_map_count.sh

. ./jenkins/common/setup_selenium.sh
# . ./jenkins/common/evaluate_force.sh
# . ./jenkins/common/load_git_submodules.sh
ssh -o StrictHostKeyChecking=no -T git@github.com
git submodule init && git submodule update || exit 1

. ./jenkins/common/launch_silo.sh

. ./jenkins/common/register_cleanup_trap.sh

DOCKER_ARGS+=(
       -v "$(pwd)/../:${WORK}"
       -v "/home/circleci/project/work/ArangoDB/utils/:/utils"
       --env=BASE_DIR=${WORK}/ArangoDB
)
# we need --init since our upgrade leans on zombies not happening:
$DOCKER run \
       "${DOCKER_ARGS[@]}" \
       --env="ASAN_OPTIONS=${ASAN_OPTIONS}" \
       --env="LSAN_OPTIONS=${LSAN_OPTIONS}" \
       --env="UBSAN_OPTIONS=${UBSAN_OPTIONS}" \
       --env="TSAN_OPTIONS=${TSAN_OPTIONS}" \
       --env="OPENBLAS_NUM_THREADS=${OPENBLAS_NUM_THREADS}" \
       --env="OMP_TOOL_LIBRARIES=/usr/lib/llvm-19/lib/libarcher.so" \
       --env='ARCHER_OPTIONS="verbose=1"' \
       \
       --pid=host \
       --init \
       \
       "${DOCKER_CONTAINER}" \
       \
       /home/release-test-automation/release_tester/mixed_download_upgrade_test.py \
       --upgrade-matrix "${UPGRADE_MATRIX}" \
       --new-version "${NEW_VERSION}" \
       --do-not-run-test-suites \
       "${RTA_ARGS[@]}" \
       "${CLI_ARGS[@]}"
result=$?

# don't need docker stop $DOCKER_TAR_NAME
CLEANUP_DOCKER_ARGS=(
    -v "$(pwd)/../../:/oskar"
)
CLEANUP_PARAMS=(
    /oskar/work/
)
. ./jenkins/common/cleanup_ownership.sh
. ./jenkins/common/gather_coredumps.sh
. ./jenkins/common/gather_sanfiles.sh

if test "${result}" -eq "0"; then
    echo "OK"
else
    echo "FAILED ${DOCKER_SUFFIX}!"
    exit 1
fi
