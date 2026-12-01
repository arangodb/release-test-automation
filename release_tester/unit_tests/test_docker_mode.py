"""starter docker mode: starter arguments and host PID resolution"""
import datetime

import pytest

from arangodb.starter.docker_mode import (
    DockerPidResolver,
    docker_starter_arguments,
    find_ready_line,
    parse_docker_timestamp,
)

READY = "INFO [cf3f4] {general} ArangoDB (version 3.12.4-3 [linux]) is ready for business. Have fun!"
FIRST_RUN_READY = f"2026-12-01T14:48:46.154636Z [1-1] {READY}\n"
SECOND_RUN_READY = f"2026-12-01T14:48:49.537297Z [1-2] {READY}\n"
SECOND_RUN_STARTED = "2026-12-01T14:48:49.212901359Z"
OTHER_LINE = "2026-12-01T14:48:49.300000Z [1-2] INFO [6ea38] {general} using endpoint 'http+tcp://[::]:18530'\n"


def test_starter_arguments_fill_the_image_template_with_the_version():
    assert docker_starter_arguments("arangodb/enterprise:{version}", "3.12.4", 1000, 1001) == [
        "--docker.image=arangodb/enterprise:3.12.4",
        "--docker.net-mode=host",
        "--docker.user=1000:1001",
        "--docker.tty=false",
    ]


def test_starter_arguments_share_the_volumes_of_the_container_the_starter_runs_in():
    arguments = docker_starter_arguments("arangodb/enterprise:{version}", "3.12.4", 0, 0, "release-test-automation-tar")
    assert arguments[-1] == "--docker.container=release-test-automation-tar"


def test_docker_timestamp_with_nanoseconds_is_truncated_to_microseconds():
    assert parse_docker_timestamp(SECOND_RUN_STARTED) == datetime.datetime(2026, 12, 1, 14, 48, 49, 212901)


def test_ready_line_of_a_previous_container_run_is_ignored():
    not_before = parse_docker_timestamp(SECOND_RUN_STARTED)
    assert find_ready_line(FIRST_RUN_READY + OTHER_LINE, not_before) is None


def test_ready_line_after_the_container_start_is_found():
    not_before = parse_docker_timestamp(SECOND_RUN_STARTED)
    found = find_ready_line(FIRST_RUN_READY + OTHER_LINE + SECOND_RUN_READY, not_before)
    assert found == datetime.datetime(2026, 12, 1, 14, 48, 49, 537297)


def test_ready_line_before_the_offset_is_ignored():
    log_text = FIRST_RUN_READY + SECOND_RUN_READY
    epoch = datetime.datetime(2000, 1, 1)
    assert find_ready_line(log_text, epoch, offset=len(log_text)) is None
    assert find_ready_line(log_text, epoch, offset=len(FIRST_RUN_READY)) == datetime.datetime(
        2026, 12, 1, 14, 48, 49, 537297
    )


class FakeDocker:
    """stands in for the docker daemon: container id -> (host pid, StartedAt)"""

    def __init__(self, states):
        self.states = states

    def __call__(self, container_id):
        return self.states[container_id]


@pytest.fixture(name="instance_dir")
def fixture_instance_dir(tmp_path):
    directory = tmp_path / "dbserver18530"
    directory.mkdir()
    # the starter writes the id without a trailing newline
    (directory / "CONTAINER").write_text("abc123")
    return directory


def write_log(instance_dir, text):
    logfile = instance_dir / "arangod.log"
    logfile.write_text(text)
    return logfile


def test_resolves_the_host_pid_once_the_current_container_is_ready(instance_dir):
    logfile = write_log(instance_dir, FIRST_RUN_READY + SECOND_RUN_READY)
    resolver = DockerPidResolver(FakeDocker({"abc123": (4711, SECOND_RUN_STARTED)}))
    assert resolver.resolve(instance_dir, logfile) == 4711


def test_no_pid_while_the_restarted_container_is_not_ready_yet(instance_dir):
    logfile = write_log(instance_dir, FIRST_RUN_READY + OTHER_LINE)
    resolver = DockerPidResolver(FakeDocker({"abc123": (4711, SECOND_RUN_STARTED)}))
    assert resolver.resolve(instance_dir, logfile) is None


def test_no_pid_while_the_container_is_not_running(instance_dir):
    logfile = write_log(instance_dir, FIRST_RUN_READY + SECOND_RUN_READY)
    resolver = DockerPidResolver(FakeDocker({"abc123": (0, SECOND_RUN_STARTED)}))
    assert resolver.resolve(instance_dir, logfile) is None


def test_no_pid_before_the_starter_wrote_the_container_file(tmp_path):
    logfile = write_log(tmp_path, SECOND_RUN_READY)
    resolver = DockerPidResolver(FakeDocker({}))
    assert resolver.resolve(tmp_path, logfile) is None


def test_no_pid_before_the_logfile_exists(instance_dir):
    resolver = DockerPidResolver(FakeDocker({"abc123": (4711, SECOND_RUN_STARTED)}))
    assert resolver.resolve(instance_dir, instance_dir / "arangod.log") is None
