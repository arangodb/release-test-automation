"""arangosh option support by version"""
import semver
import pytest

from arangodb.sh import arangosh_supports_jwt_token


@pytest.mark.parametrize(
    "version, supported",
    [
        ("3.11.14", False),
        ("3.12.4", False),
        ("3.12.5", False),
        ("3.12.6", True),
        ("3.12.6-nightly", True),
        ("3.12.13", True),
        ("4.0.0", True),
    ],
)
def test_jwt_token_option_exists_since_3_12_6(version, supported):
    assert arangosh_supports_jwt_token(semver.VersionInfo.parse(version)) == supported
