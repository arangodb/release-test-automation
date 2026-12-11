#!/usr/bin/env python3
"""versioned api test suite"""
import inspect
import re

import api_tests.helpers.request_helper as rh

from semver import VersionInfo

from api_tests.test_suites.api_test_suite import APITestSuite
from test_suites_core.base_test_suite import testcase

HTTP_OK_CODES = [200, 201, 202]
MIN_ARANGO_VERSION = VersionInfo.parse("3.12.8")
V0_API_ARANGO_VERSION = VersionInfo.parse("3.12.8")
V1_API_ARANGO_VERSION = VersionInfo.parse("4.0.0")
V0_API_VERSION = "v0"
V1_API_VERSION = "v1"
EXPERIMENTAL_API_VERSION = "experimental"


class VersionedAPITestSuite(APITestSuite):
    """API Tests - versioned api tests"""

    def __init__(self, starter_instance):
        super().__init__(starter_instance)
        if self.current_version < MIN_ARANGO_VERSION:
            self.__class__.is_disabled = True
            # pylint: disable=no-member
            self.__class__.disable_reasons.append("Test suite is only applicable to versions 3.12.8 and newer.")
        self.requests_data = self.requests_data[self.__class__.__name__]

    @testcase("2.1 Versioned API - supported API versions to Arango version mapping")
    def test_api_arango_version_mapping(self):
        """api versions to arango version mapping"""

        request_data = self.requests_data[str(inspect.currentframe().f_code.co_name)]
        request_result = self.execute_request(request_data)["json"]
        # verify response contains info on supported, deprecated and requested APIs
        assert {"apiVersions", "deprecatedApiVersions", "requestedApiVersion"}.issubset(request_result.keys())
        # verify correct supported and requested API versions are returned depending on Arango version
        expected_api_version = V0_API_VERSION if self.current_version < V1_API_ARANGO_VERSION else V1_API_VERSION
        assert len(request_result["apiVersions"]) >= 1
        assert request_result["apiVersions"][0].startswith(expected_api_version)
        assert request_result["requestedApiVersion"] == expected_api_version

    @testcase("2.2 Versioned API - API paths with and without API prefix are supported")
    def test_api_paths_with_wo_prefix(self):
        """api paths with and without api prefix are supported"""

        request1_data = self.requests_data[str(inspect.currentframe().f_code.co_name)]
        request2_data = rh.clone_request_data(request1_data)
        supported_api_version = self.get_major_api_version()
        request1_data = rh.update_request_data(
            request1_data, VersionedAPITestSuite.get_api_version_prefix(supported_api_version)
        )
        request2_data = rh.update_request_data(request2_data, "")
        request1_result = self.execute_request(request1_data)
        request2_result = self.execute_request(request2_data)
        # verify response codes are in 20x range for both requests
        assert request1_result["code"] in HTTP_OK_CODES
        assert request2_result["code"] in HTTP_OK_CODES

    @testcase("2.3 Versioned API - API version v1 is not supported in Arango 3.12.8+")
    def test_api_v1_in_arango_3_12(self):
        """v1 API is not supported in Arango 3.12.8+"""

        if self.current_version < V1_API_ARANGO_VERSION:
            request_data = self.requests_data[str(inspect.currentframe().f_code.co_name)]
            request_data = rh.update_request_data(
                request_data, VersionedAPITestSuite.get_api_version_prefix(V1_API_VERSION)
            )
            request_result = self.execute_request(request_data)
            # verify response code is 404 (Not found)
            assert request_result["code"] == 404

    @testcase("2.4 Versioned API - API version v0 is not supported in Arango 4.0.0+")
    def test_api_v0_in_arango_4(self):
        """v0 API is not supported in Arango 4.0.0+"""

        if self.current_version >= V1_API_ARANGO_VERSION:
            request_data = self.requests_data[str(inspect.currentframe().f_code.co_name)]
            request_data = rh.update_request_data(
                request_data, VersionedAPITestSuite.get_api_version_prefix(V0_API_VERSION)
            )
            request_result = self.execute_request(request_data)
            # verify response codes is 404 (Not found)
            assert request_result["code"] == 404

    @testcase("2.5 Versioned API - OpenAPI documentation")
    def test_api_openapi_doc(self):
        """OpenAPI documentation"""

        request_data = self.requests_data[str(inspect.currentframe().f_code.co_name)]
        supported_api_version = self.get_major_api_version()
        request_data = rh.update_request_data(
            request_data, VersionedAPITestSuite.get_api_version_prefix(supported_api_version)
        )
        request_result = self.execute_request(request_data)
        # verify response codes is in 20x range
        assert request_result["code"] in HTTP_OK_CODES
        # verify API version prefix in paths
        paths = request_result["json"]["paths"].keys()
        api_version_prefix = VersionedAPITestSuite.get_api_version_prefix(supported_api_version)
        if self.current_version < V1_API_ARANGO_VERSION:
            assert all(((not str(path).startswith(api_version_prefix)) for path in paths))
        else:
            assert all((str(path).startswith(api_version_prefix) for path in paths))

    @testcase("2.6 Versioned API - Experimental API (Activities)")
    def test_api_experimental_api(self):
        """experimental API - activities"""

        request_data = self.requests_data[str(inspect.currentframe().f_code.co_name)]
        request_data = rh.update_request_data(
            request_data, VersionedAPITestSuite.get_api_version_prefix(EXPERIMENTAL_API_VERSION)
        )
        request_result = self.execute_request(request_data)
        # verify response codes is in 20x range
        assert request_result["code"] in HTTP_OK_CODES
        # verify response payload
        assert "activities" in request_result["json"].keys()

    @testcase("2.7 Versioned API - X-Arango-Api-Version header")
    def test_api_x_arango_api_version_header(self):
        """X-Arango-Api-Version header"""

        x_arango_api_version_header = "X-Arango-Api-Version"
        request_data = self.requests_data[str(inspect.currentframe().f_code.co_name)]
        supported_api_version = self.get_major_api_version()
        request_data = rh.update_request_data(
            request_data, VersionedAPITestSuite.get_api_version_prefix(supported_api_version)
        )
        request_result = self.execute_request(request_data)
        supported_api_versions = self.get_supported_api_versions()
        print(request_result["headers"])
        # verify response headers
        if self.current_version < V1_API_ARANGO_VERSION:
            assert x_arango_api_version_header not in request_result["headers"].keys()
        else:
            assert x_arango_api_version_header in request_result["headers"].keys()
            assert request_result["headers"][x_arango_api_version_header] == supported_api_versions[0]

    @testcase("2.8 Versioned API - Invalid API version prefix handling")
    def test_api_incorrect_api_version_handling(self):
        """invalid API version prefix handling"""

        invalid_api_version = "v007.7"
        request_data = self.requests_data[str(inspect.currentframe().f_code.co_name)]
        request_data = rh.update_request_data(
            request_data, VersionedAPITestSuite.get_api_version_prefix(invalid_api_version)
        )
        request_result = self.execute_request(request_data)
        # verify response code is 404 (Not found) and error message correctness
        assert request_result["code"] == 404
        assert request_result["json"]["errorMessage"].startswith("invalid API version")
        assert invalid_api_version in request_result["json"]["errorMessage"]

    @testcase("2.9 Versioned API - API version format depending on Arango version")
    def test_api_incorrect_api_version_handling(self):
        """API version format depending on Arango version"""

        request_data = self.requests_data[str(inspect.currentframe().f_code.co_name)]
        request_result = self.execute_request(request_data)["json"]
        api_version = request_result["apiVersions"][0]
        # verify api version is major.minor-branch for v4.0.0+ or v0 for 3.12.8+
        if self.current_version < V1_API_ARANGO_VERSION:
            assert re.search("^v0$", api_version) is not None
        else:
            assert re.search(r"^v[1-2]\.\d-\d{1,2}$", api_version) is not None

    def get_supported_api_versions(self):
        """get all supported API versions"""
        request_data = self.requests_data["get_api_version"]
        return self.execute_request(request_data)["json"]["apiVersions"]

    def get_major_api_version(self):
        """get major API version from the first entry of supported API versions list"""
        response = self.get_supported_api_versions()
        return response[0].split(".")[0]

    @staticmethod
    def get_api_version_prefix(api_version):
        """get API version prefix"""
        return f"/_arango/{api_version}"
