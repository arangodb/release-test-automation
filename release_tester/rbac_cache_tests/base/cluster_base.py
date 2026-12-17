# pylint: disable=duplicate-code
"""RBAC cache tests: Cluster (base)"""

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


class RBACCacheClusterBaseTestSuite(RBACCacheBaseTestSuite):
    """RBAC cache tests: Cluster (base class)"""

    # pylint: disable=attribute-defined-outside-init
    @step
    def start_cluster(self, rbac_cache_options):
        """start a local cluster setup"""
        self.runner = make_runner(
            runner_type=RunnerType.CLUSTER_RBAC,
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
        self.starter = self.runner.starter_instances[0]
