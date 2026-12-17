"""base class for RBAC cache test suites"""

# pylint: disable=import-error
import semver

from arangodb.async_client import CliExecutionException
from arangodb.installers import create_config_installer_set
from reporting.reporting_utils import step
from test_suites_core.base_test_suite import run_after_suite, run_after_each_testcase
from test_suites_core.cli_test_suite import CliStartedTestSuite, CliTestSuiteParameters
from tools.killall import kill_all_processes

from operator_integration_tests.helpers.rbac_helper import RBACHelper

V1_API_ARANGO_VERSION = semver.VersionInfo.parse("4.0.0")
V0_API_VERSION = "v0"
V1_API_VERSION = "v1"


class RBACCacheBaseTestSuite(CliStartedTestSuite):
    """base class for RBAC cache test suites"""

    # pylint: disable=too-many-instance-attributes disable=too-many-boolean-expressions
    def __init__(self, params: CliTestSuiteParameters):
        super().__init__(params)
        self.current_version = semver.VersionInfo.parse(self.new_version.split("-")[0])
        eligible, reason = self._check_versions_eligible()
        if not eligible:
            self.__class__.is_disabled = True
            # pylint: disable=no-member
            self.__class__.disable_reasons.append(reason)
        self.sub_suite_name = self.__doc__ if self.__doc__ else self.__class__.__name__
        self.installer_set = create_config_installer_set(
            versions=[self.old_version, self.new_version] if self.old_version else [self.new_version],
            base_config=self.base_cfg,
            deployment_mode="all",
            run_properties=self.run_props,
            force_manual_upgrade=False,
        )
        self.installer = self.installer_set[0][1]
        self.starter = None
        self.instance = None
        self.runner = None
        self.passvoid = ""
        self.publicip = self.base_cfg.publicip
        self.arangod_url = f"http://{self.publicip}:8529"
        self.parent_test_suite_name = (
            f"RBAC cache test suite: ArangoDB v. {str(self.new_version)} ({self.installer.installer_type})"
        )
        self.api_version = V1_API_VERSION if self.current_version >= V1_API_ARANGO_VERSION else V0_API_VERSION
        # RBACHelper instance and SU token come from RBAC runner
        self.rbh = None
        self.su_token = None

    def _check_versions_eligible(self):
        """Check that test suite is compatible with ArangoDB versions that are being tested.
        If not, disable test suite.
        """
        if self.new_version is not None and not RBACCacheBaseTestSuite.is_rbac_cache_supported(self.current_version):
            return False, "This test suite is only applicable to versions 3.12.15 and higher"
        else:
            return True, None

    def init_child_class(self, child_class):
        """initialize the child class"""
        return child_class(self.params)

    @run_after_each_testcase
    def teardown(self):
        """RBAC cache base test suite: teardown"""
        if self.runner:
            self.runner.starter_shutdown()
            # self.runner.cleanup()
        if self.rbh is not None:
            self.rbh.stop_operator_services()
        kill_all_processes()

    @staticmethod
    def is_rbac_cache_supported(current_version):
        if current_version.prerelease and not str(current_version.prerelease).startswith("nightly"):
            return False
        return current_version.finalize_version() >= semver.VersionInfo.parse("3.12.15")
