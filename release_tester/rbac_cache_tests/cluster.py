"""RBAC cache tests: Cluster"""

from arangodb.instance import InstanceType
from rbac_cache_tests.common_test_suite import RBACCacheCommonTestSuite
from rbac_cache_tests.common_test_suite import RBAC_CACHE_OPTIONS
from rbac_cache_tests.base.cluster_base import RBACCacheClusterBaseTestSuite
from test_suites_core.base_test_suite import testcase

# pylint: disable=import-error
from test_suites_core.cli_test_suite import CliTestSuiteParameters
from operator_integration_tests.helpers.rbac_helper import RBACHelper


class RBACCacheClusterTestSuite(RBACCacheCommonTestSuite, RBACCacheClusterBaseTestSuite):
    """RBAC cache tests: Cluster"""

    def __init__(self, params: CliTestSuiteParameters):
        super().__init__(params)
        self.instance_type = InstanceType.COORDINATOR

    @testcase("1. RBAC cache: default settings - Cluster")
    def test_rbac_cache_default_parameters(self):
        """RBAC cache with default settings - Cluster"""
        default_cache_item_lifetime = 60
        rbac_cache_params = [f"--args.all.{RBAC_CACHE_OPTIONS[1]}={default_cache_item_lifetime}"]
        self.start_cluster(rbac_cache_params)
        super().test_rbac_cache_default_parameters(default_cache_item_lifetime, self.instance_type)

    @testcase("2. RBAC cache: cache can be disabled - Cluster")
    def test_rbac_cache_can_be_disabled(self):
        """RBAC cache can be disabled - Cluster"""
        rbac_cache_params = [f"--args.all.{RBAC_CACHE_OPTIONS[0]}=false"]
        self.start_cluster(rbac_cache_params)
        super().test_rbac_cache_can_be_disabled(self.instance_type)

    @testcase("3. RBAC cache: cache item lifetime - Cluster")
    def test_rbac_cache_item_lifetime(self):
        """RBAC cache item lifetime can be changed - Cluster"""
        cache_item_lifetime = 30
        rbac_cache_params = [f"--args.all.{RBAC_CACHE_OPTIONS[1]}={cache_item_lifetime}"]
        self.start_cluster(rbac_cache_params)
        super().test_rbac_cache_item_lifetime(cache_item_lifetime, self.instance_type)

    @testcase("4. RBAC cache: max number of cached items - Cluster")
    def test_rbac_cache_max_items(self):
        """RBAC cache max number of cached items can be changed - Cluster"""
        max_number_of_cached_items = 50
        rbac_cache_params = [f"--args.all.{RBAC_CACHE_OPTIONS[2]}={max_number_of_cached_items}"]
        self.start_cluster(rbac_cache_params)
        super().test_rbac_cache_max_items(self.instance_type)
