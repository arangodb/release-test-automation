"""ArangodInstance takes its PID from an injected resolver instead of the logfile"""
import os

import psutil
import pytest
import semver

import arangodb.instance
from arangodb.instance import ArangodInstance


class ScriptedResolver:
    """answers resolve() calls from a fixed script, recording the offsets asked for"""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.offsets = []

    def resolve(self, instance_dir, logfile, offset=0):
        self.offsets.append(offset)
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


@pytest.fixture(autouse=True)
def fast_polling(monkeypatch):
    real_sleep = arangodb.instance.time.sleep
    monkeypatch.setattr(arangodb.instance.time, "sleep", lambda _: real_sleep(0.001))


def make_instance(tmp_path, resolver):
    return ArangodInstance(
        "dbserver",
        18530,
        "localhost",
        "127.0.0.1",
        tmp_path,
        "passvoid",
        False,
        semver.VersionInfo.parse("3.12.4"),
        True,
        pid_resolver=resolver,
    )


def test_pid_and_process_come_from_the_resolver(tmp_path):
    instance = make_instance(tmp_path, ScriptedResolver(os.getpid()))
    instance.detect_pid(ppid=0)
    assert instance.pid == os.getpid()
    assert instance.instance == psutil.Process(os.getpid())


def test_polls_until_the_resolver_finds_the_pid(tmp_path):
    resolver = ScriptedResolver(None, None, os.getpid())
    instance = make_instance(tmp_path, resolver)
    instance.detect_pid(ppid=0)
    assert instance.pid == os.getpid()
    assert len(resolver.offsets) == 3


def test_passes_the_logfile_offset_on(tmp_path):
    resolver = ScriptedResolver(os.getpid())
    make_instance(tmp_path, resolver).detect_pid(ppid=0, offset=1234)
    assert resolver.offsets == [1234]


def test_gives_up_after_the_deadline(tmp_path, monkeypatch):
    monkeypatch.setattr(arangodb.instance, "DETECT_PID_DEADLINE", 0.05)
    instance = make_instance(tmp_path, ScriptedResolver(None))
    with pytest.raises(TimeoutError):
        instance.detect_pid(ppid=0)
