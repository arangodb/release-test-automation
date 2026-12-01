#!/bin/bash
# arangods run in containers spawned by the starter via the host docker socket.
# They use --docker.net-mode=host, so everything else has to live on the host network too.
. ./jenkins/common/detect_podman.sh
DOCKER_SUFFIX=tar
DOCKER_NETWORK_NAME=host
. ./jenkins/common/default_variables.sh

. ./jenkins/common/setup_docker.sh

. ./jenkins/common/set_max_map_count.sh

. ./jenkins/common/setup_selenium.sh
. ./jenkins/common/evaluate_force.sh
. ./jenkins/common/load_git_submodules.sh

. ./jenkins/common/launch_silo.sh

. ./jenkins/common/register_cleanup_trap.sh

# The starter only removes its arangod containers on a graceful shutdown;
# RTA kills it on failures. Its containers are prefixed with our container name.
remove_starter_containers() {
    ${DOCKER} ps -aq \
              --filter label=created-by=arangodb-starter \
              --filter "name=^${DOCKER_NAME}-" \
        | xargs -r ${DOCKER} rm -f
}
remove_starter_containers
TRAP_CLEANUP+=(remove_starter_containers)

# we need --init since our upgrade leans on zombies not happening:
$DOCKER run \
       "${DOCKER_ARGS[@]}" \
       \
       -v "${MOUNT_DOCKER_SOCKET}" \
       --env="ENDPOINT=http://127.0.0.1:9000" \
       --pid=host \
       --init \
       \
       "${DOCKER_NAMESPACE}${DOCKER_TAG}" \
       \
       /home/release-test-automation/release_tester/full_download_upgrade.py \
       --old-version "${OLD_VERSION}" \
       --new-version "${NEW_VERSION}" \
       --zip \
       --docker-image-template "arangodb/enterprise:{version}" \
       --docker-starter-container "${DOCKER_NAME}" \
       \
       "${RTA_ARGS[@]}" \
       "${@}"
result=$?

. ./jenkins/common/cleanup_ownership.sh
. ./jenkins/common/gather_coredumps.sh

if test "${result}" -eq "0"; then
    echo "OK"
else
    echo "FAILED ${DOCKER_SUFFIX}!"
    exit 1
fi
