"""RBAC cache tests: common test suite"""

import json
import inspect
from pathlib import Path

import rbac_cache_tests.helpers.request_helper as rh
import rbac_cache_tests.helpers.general_helper as gh

from rbac_cache_tests.base.rbac_cache_base import RBACCacheBaseTestSuite
from test_suites_core.base_test_suite import testcase, run_before_each_testcase, run_after_each_testcase
from reporting.reporting_utils import step
from arangodb.instance import InstanceType

# pylint: disable=import-error
from test_suites_core.cli_test_suite import CliTestSuiteParameters
from operator_integration_tests.helpers.rbac_helper import RBACHelper
from operator_integration_tests.helpers.rbac_helper import HTTP_OK_CODES

RBAC_CACHE_OPTIONS = ["server.rbac-cache", "server.rbac-cache-item-lifetime", "server.rbac-cache-max-items"]


class RBACCacheCommonTestSuite(RBACCacheBaseTestSuite):
    def __init__(self, params: CliTestSuiteParameters):
        super().__init__(params)
        self.suite_name = "RBAC Cache tests"
        self.requests_data = {}
        requests_data_json_path = f"{Path(__file__).parent.resolve()}/request_data/requests.json"
        with open(requests_data_json_path, "r", encoding="utf-8") as file:
            self.requests_data = json.load(file)
        self.test_data = {}
        test_data_json_path = f"{Path(__file__).parent.resolve()}/test_data/test_data.json"
        with open(test_data_json_path, "r", encoding="utf-8") as file:
            self.test_data = json.load(file)
        self.user_name = None
        self.user_token = None
        self.test_setup_ok = True
        self.set_api_version_in_test_data()

    def create_test_user(self):
        """Create user, generate user token and create test data"""
        self.user_name = gh.generate_username()
        # create new regular user
        print(f"creating test user '{self.user_name}'...")
        request_data = self.requests_data["users"]["create_user"]
        request_data = rh.update_request_data(
            request_data, payload_param_1=self.user_name, payload_param_2=self.user_name, auth_token=self.su_token
        )
        rh.execute_request(request_data, self.arangod_url)
        # create user token
        self.user_token = self.rbh.generate_user_token(self.user_name)

    def set_permissions_for_test_user(self):
        # create test data
        print(f"setting permissions for test user {self.user_name} ...")
        response_codes = []
        user = self.user_name
        policy_1, policy_2 = "read-db", "use-api"
        role, role_binding = "db-reader", "db-reader"
        # create policies
        request_data_1 = self.requests_data["management api - policy"]["create_policy"]
        request_data_2 = rh.clone_request_data(request_data_1)
        policy_1_data = self.test_data["policies"][policy_1]
        policy_2_data = self.test_data["policies"][policy_2]
        request_data_1 = rh.update_request_data(
            request_data_1,
            payload_param_1=policy_1_data["effect"],
            payload_param_2=policy_1_data["actions"][0],
            payload_param_3=policy_1_data["resources"][0],
            endpoint_param_1=policy_1,
            auth_token=self.su_token,
        )
        request_data_2 = rh.update_request_data(
            request_data_2,
            payload_param_1=policy_2_data["effect"],
            payload_param_2=policy_2_data["actions"][0],
            payload_param_3=policy_2_data["resources"][0],
            endpoint_param_1=policy_2,
            auth_token=self.su_token,
        )
        response_codes.append(rh.execute_request(request_data_1, self.rbh.sidecar_url)["code"])
        response_codes.append(rh.execute_request(request_data_2, self.rbh.sidecar_url)["code"])
        # create role
        request_data = self.requests_data["management api - role"]["create_role"]
        request_data = rh.update_request_data(
            request_data,
            payload_param_1=policy_1,
            payload_param_2=policy_2,
            endpoint_param_1=role,
            auth_token=self.su_token,
        )
        response_codes.append(rh.execute_request(request_data, self.rbh.sidecar_url)["code"])
        # create role binding
        request_data = self.requests_data["management api - role binding"]["create_role_binding"]
        role_binding_data = self.test_data["role bindings"][role_binding]
        request_data = rh.update_request_data(
            request_data,
            payload_param_1=role_binding_data["effect"],
            payload_param_2=role_binding_data["actions"][0],
            payload_param_3=role_binding_data["resources"][0],
            endpoint_param_1=user,
            endpoint_param_2=role,
            auth_token=self.su_token,
        )
        response_codes.append(rh.execute_request(request_data, self.rbh.sidecar_url)["code"])
        # give system time to sync changes
        gh.delay_execution()
        self.test_setup_ok = all([code in HTTP_OK_CODES for code in response_codes])
        print(
            f"{'permissions set successfully...' if self.test_setup_ok else '!!! error while setting permissions !!!'}"
        )

    def test_list_collections_with_test_user(self):
        """User with correct role binding can list system collections"""
        with step("user with 'db-reader' role can list collections"):
            request_data = self.requests_data["collections"]["list_collections"]
            request_data = rh.update_request_data(request_data, auth_token=self.user_token)
            request_result = rh.execute_request(request_data, self.arangod_url)
            assert request_result["code"] == 200

    def test_logfiles_contain_entry_with_text(self, text: str, instance_type: InstanceType):
        """check that arangod log files contain entry with text"""
        with step("check arangod log files contain entry with text"):
            for starter in self.runner.starter_instances:
                for logfile in [
                    arangod.logfile for arangod in starter.all_instances if arangod.instance_type == instance_type
                ]:
                    text_found = False
                    with open(logfile, "r", encoding="utf-8") as file:
                        for line in file:
                            if text in line:
                                text_found = True
                                break
                    # pylint: disable=no-else-return disable=no-else-continue
                    if text_found:
                        continue
                    else:
                        raise Exception(f"Log file {str(logfile)} doesn't contain expected text: {text}")

    def test_logfiles_do_not_contain_entry_with_text(self, text: str, instance_type: InstanceType):
        """check that arangod log files do not contain entry with text"""
        for starter in self.runner.starter_instances:
            for logfile in [
                arangod.logfile for arangod in starter.all_instances if arangod.instance_type == instance_type
            ]:
                with open(logfile, "r", encoding="utf-8") as file:
                    for line in file:
                        if text in line:
                            raise Exception(f"Log file {str(logfile)} contains unexpected text: {text}")

    def test_rbac_cache_default_parameters(self, item_lifetime: int, instance_type: InstanceType):
        self.create_test_user()
        self.set_permissions_for_test_user()
        self.test_list_collections_with_test_user()
        self.runner.create_backup(f"{str(inspect.currentframe().f_code.co_name)}_{self.new_version}")
        gh.delay_execution()
        expected_text_in_log_entry = f"option '--{RBAC_CACHE_OPTIONS[1]}' used in configuration"
        self.test_logfiles_contain_entry_with_text(expected_text_in_log_entry, instance_type)
        expected_text_in_log_entry = f"permissions are cached for {item_lifetime} seconds"
        self.test_logfiles_contain_entry_with_text(expected_text_in_log_entry, instance_type)

    def test_rbac_cache_can_be_disabled(self, instance_type: InstanceType):
        self.create_test_user()
        self.set_permissions_for_test_user()
        self.test_list_collections_with_test_user()
        self.runner.create_backup(f"{str(inspect.currentframe().f_code.co_name)}_{self.new_version}")
        gh.delay_execution()
        expected_text_in_log_entry = f"option '--{RBAC_CACHE_OPTIONS[0]}' used in configuration"
        self.test_logfiles_contain_entry_with_text(expected_text_in_log_entry, instance_type)
        expected_text_in_log_entry = f"option '--{RBAC_CACHE_OPTIONS[1]}' used in configuration"
        self.test_logfiles_contain_entry_with_text(expected_text_in_log_entry, instance_type)
        expected_text_in_log_entry = "permissions are not cached"
        self.test_logfiles_contain_entry_with_text(expected_text_in_log_entry, instance_type)

    def test_rbac_cache_item_lifetime(self, item_lifetime: int, instance_type: InstanceType):
        self.create_test_user()
        self.set_permissions_for_test_user()
        self.test_list_collections_with_test_user()
        self.runner.create_backup(f"{str(inspect.currentframe().f_code.co_name)}_{self.new_version}")
        gh.delay_execution()
        expected_text_in_log_entry = f"option '--{RBAC_CACHE_OPTIONS[1]}' used in configuration"
        self.test_logfiles_contain_entry_with_text(expected_text_in_log_entry, instance_type)
        expected_text_in_log_entry = f"permissions are cached for {item_lifetime} seconds"
        self.test_logfiles_contain_entry_with_text(expected_text_in_log_entry, instance_type)

    def test_rbac_cache_max_items(self, instance_type: InstanceType):
        self.create_test_user()
        self.set_permissions_for_test_user()
        self.test_list_collections_with_test_user()
        self.runner.create_backup(f"{str(inspect.currentframe().f_code.co_name)}_{self.new_version}")
        gh.delay_execution()
        expected_text_in_log_entry = f"option '--{RBAC_CACHE_OPTIONS[1]}' used in configuration"
        self.test_logfiles_contain_entry_with_text(expected_text_in_log_entry, instance_type)
        expected_text_in_log_entry = f"option '--{RBAC_CACHE_OPTIONS[2]}' used in configuration"
        self.test_logfiles_contain_entry_with_text(expected_text_in_log_entry, instance_type)

    def set_api_version_in_test_data(self):
        self.test_data = gh.update_test_data(self.test_data, test_data_param=self.api_version)
