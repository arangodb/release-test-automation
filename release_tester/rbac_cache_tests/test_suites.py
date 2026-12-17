from copy import deepcopy

from rbac_cache_tests.base.rbac_cache_base import RBACCacheBaseTestSuite
from rbac_cache_tests.single_server import RBACCacheSingleServerTestSuite
from rbac_cache_tests.cluster import RBACCacheClusterTestSuite
from test_suites_core.base_test_suite import run_before_suite, run_after_suite
from test_suites_core.cli_test_suite import CliTestSuiteParameters


class RBACCacheTestSuite(RBACCacheBaseTestSuite):

    child_test_suites = [RBACCacheSingleServerTestSuite, RBACCacheClusterTestSuite]

    def __init__(self, params: CliTestSuiteParameters):
        local_params = deepcopy(params)
        local_params.old_version = None
        super().__init__(local_params)

    @run_before_suite
    def install_package(self):
        """install server package"""
        self.installer.install_server_package()
        self.installer.stop_service()

    @run_after_suite
    def uninstall_package(self):
        """uninstall package"""
        self.installer.un_install_server_package()
        self.installer.cleanup_system()
