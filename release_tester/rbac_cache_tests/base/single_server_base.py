# pylint: disable=duplicate-code
"""RBAC cache tests: Single server (base)"""

# pylint: disable=import-error
from arangodb.installers import RunProperties
from arangodb.instance import InstanceType
from arangodb.starter.deployments import make_runner, RunnerType
from arangodb.starter.deployments.none import NoStarter
from rbac_cache_tests.base.rbac_cache_base import RBACCacheBaseTestSuite
from reporting.reporting_utils import step
from test_suites_core.base_test_suite import run_before_suite, run_after_suite, run_after_each_testcase

from operator_integration_tests.helpers.rbac_helper import RBACHelper
from operator_integration_tests.helpers.rbac_helper import RBAC_SERVICE_GATEWAY


class RBACCacheSingleServerBaseTestSuite(RBACCacheBaseTestSuite):
    """RBAC cache tests: Single server (base class)"""

    # pylint: disable=attribute-defined-outside-init
    @step
    def start_single_server(self, rbac_cache_options):
        """start a single server setup"""
        self.runner = make_runner(
            runner_type=RunnerType.SINGLE_RBAC,
            abort_on_error=False,
            installer_set=self.installer_set,
            selenium_worker="none",
            selenium_driver_args=[],
            selenium_include_suites=[],
            runner_properties=RunProperties(
                enterprise=True,
                encryption_at_rest=False,
                ssl=False,
            ),
        )
        self.rbh = self.runner.rbh
        self.su_token = self.runner.su_token
        self.runner.starter_prepare_env(rbac_cache_options)
        self.runner.starter_run()
        self.runner.finish_setup()
        self.runner.starter_instance.detect_arangosh_instances(self.runner.starter_instance, self.runner.cfg.version)
        self.starter = self.runner.starter_instance
