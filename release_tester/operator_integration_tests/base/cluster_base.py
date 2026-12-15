# pylint: disable=duplicate-code
"""Operator integration tests: cluster (base)"""
import subprocess
import platform

# pylint: disable=import-error
from arangodb.installers import RunProperties
from arangodb.instance import InstanceType
from arangodb.starter.deployments import make_runner, RunnerType
from arangodb.starter.deployments.none import NoStarter
from operator_integration_tests.base.operator_integration_base import OperatorIntegrationBaseTestSuite
from reporting.reporting_utils import step
from test_suites_core.base_test_suite import run_before_suite, run_after_suite

from operator_integration_tests.helpers.rbac_helper import RBACHelper
from operator_integration_tests.helpers.rbac_helper import RBAC_SERVICE_GATEWAY


class OperatorIntegrationClusterBaseTestSuite(OperatorIntegrationBaseTestSuite):
    """Operator integration tests: cluster (base class)"""

    @run_before_suite
    def start(self):
        """start a local cluster setup before running tests"""
        self.start_cluster()

    # pylint: disable=attribute-defined-outside-init
    @step
    def start_cluster(self):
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
        arch = "arm64" if platform.machine().lower() in ["arm64", "aarch64"] else "x86_64"
        self.rbh = self.runner.rbh
        self.su_token = self.runner.su_token
        self.runner.starter_prepare_env()
        self.runner.starter_run()
        self.runner.finish_setup()
        self.starter = self.runner.starter_instances[0]
        print("run arangobackup now!!!")
        cmd = f"/tmp/arangodb4e-client-linux-{self.starter.cfg.version}_{arch}/bin/arangobackup --log.foreground-tty true --log.force-direct true --server.endpoint tcp://localhost:8529 --server.username admin --server.password admin create --label empty_backup"
        subprocess.run(cmd, shell=True)
