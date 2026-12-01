"""
The starter runs each arangod in its own docker container (--docker.image).
arangod logs its PID from inside the container namespace (usually 1),
so the host PID has to come from the docker daemon instead of the logfile.
"""
import datetime
import re
from pathlib import Path

from arangodb.instance import log_line_get_date

READY_FOR_BUSINESS = "is ready for business."
DOCKER_TIMESTAMP = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?Z$")


def docker_starter_arguments(image_template, version, uid, gid, starter_container=""):
    """starter arguments to run its arangods as containers of the image matching `version`"""
    arguments = [
        "--docker.image=" + image_template.format(version=version),
        # RTA addresses all instances via localhost
        "--docker.net-mode=host",
        # host user can signal the processes and clean up the data dirs
        f"--docker.user={uid}:{gid}",
        "--docker.tty=false",
    ]
    if starter_container:
        # the arangods get the volumes of the starter's container, so paths RTA hands
        # to the server (makedata models, rclone, keyfiles) resolve the same way there
        arguments.append("--docker.container=" + starter_container)
    return arguments


def parse_docker_timestamp(value):
    """docker reports nanoseconds, datetime only holds microseconds"""
    match = DOCKER_TIMESTAMP.match(value)
    if match is None:
        raise ValueError("unexpected docker timestamp: " + value)
    seconds, fraction = match.groups()
    microseconds = int((fraction or "0")[:6].ljust(6, "0"))
    return datetime.datetime.strptime(seconds, "%Y-%m-%dT%H:%M:%S").replace(microsecond=microseconds)


def find_ready_line(log_text, not_before, offset=0):
    """timestamp of the first 'ready for business' line after `offset` logged at or after `not_before`"""
    for line in log_text[offset:].splitlines():
        if READY_FOR_BUSINESS in line:
            logged_at = log_line_get_date(line)
            if logged_at >= not_before:
                return logged_at
    return None


class DockerPidResolver:
    """finds the host PID of the container the starter currently runs for an instance directory"""

    def __init__(self, inspect_state):
        """inspect_state: container id -> (host pid, StartedAt); pid 0 means not running"""
        self.inspect_state = inspect_state

    def resolve(self, instance_dir: Path, logfile: Path, offset=0):
        """host PID once the current container is ready for business, else None"""
        container_file = instance_dir / "CONTAINER"
        if not container_file.exists() or not logfile.exists():
            return None
        pid, started_at = self.inspect_state(container_file.read_text(encoding="utf-8").strip())
        if pid == 0:
            return None
        log_text = logfile.read_text(encoding="utf-8", errors="backslashreplace")
        if find_ready_line(log_text, parse_docker_timestamp(started_at), offset) is None:
            return None
        return pid


def docker_daemon_inspect_state():
    """inspect_state adapter talking to the local docker daemon"""
    # pylint: disable=import-outside-toplevel
    import docker

    client = docker.from_env()

    def inspect_state(container_id):
        state = client.containers.get(container_id).attrs["State"]
        return state["Pid"], state["StartedAt"]

    return inspect_state
