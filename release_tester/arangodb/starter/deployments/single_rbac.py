#!/usr/bin/env python
""" launch and manage an arango deployment using the starter"""
import logging
import os
from pathlib import Path

import semver
from tools.interact import prompt_user
from tools.killall import get_all_processes
from arangodb.instance import InstanceType
from arangodb.installers import RunProperties
from arangodb.installers.depvar import RunnerProperties
from arangodb.starter.manager import StarterManager
from arangodb.starter.deployments.runner import Runner
from arangodb.starter.deployments.single import Single
import tools.loghelper as lh

from reporting.reporting_utils import step
from api_tests.test_suites.api_test_suite import APITestSuite

from operator_integration_tests.helpers.rbac_helper import RBAC_SERVICE_GATEWAY
from operator_integration_tests.helpers.rbac_helper import RBACHelper

ARANGO_WITH_RBAC_MIN_VERSION = semver.VersionInfo.parse("3.12.11")
ARANGO_WITH_RBAC_CACHE_MIN_VERSION = semver.VersionInfo.parse("3.12.15")


class SingleRBAC(Single):
    """this runs a single server RBAC setup"""

    # pylint: disable=too-many-arguments disable=too-many-instance-attributes disable=unused-argument
    def __init__(
        self,
        runner_type,
        abort_on_error,
        installer_set,
        selenium,
        selenium_driver_args,
        selenium_include_suites,
        rp: RunProperties,
    ):
        Runner.__init__(
            self,
            runner_type,
            abort_on_error,
            installer_set,
            RunnerProperties(rp, "Single_RBAC", 400, 500, True, 1),
            selenium,
            selenium_driver_args,
            selenium_include_suites,
        )

        self.starter_instance = None
        self.backup_instance_count = 1
        self.success = False
        os.environ.pop("RBAC_ADMIN_USER", None)
        RBACHelper(self.cfg.base_test_dir).create_jwt_folder_and_secret()
        self.installer_type = installer_set[0][1].installer_type
        self.name = self.name if self.is_rbac_supported() else f"{self.name}_CLASSIC"
        # instantiate RBACHelper and do RBAC related setup
        if self.is_rbac_supported():
            self.rbh = RBACHelper(self.cfg.base_test_dir)
            self.rbh.provision_operator()
            self.su_token = self.rbh.generate_su_token()
            self.username = "admin"
            self.passvoid = self.username

    def starter_prepare_env_impl(self, more_opts=None):
        if not self.is_rbac_supported():
            super().starter_prepare_env_impl(more_opts)
        else:
            os.environ["RBAC_ADMIN_USER"] = self.username
            if more_opts is None:
                more_opts = []
            rbac_options = [
                "--args.all.server.rest-server=true",
                "--args.all.server.harden=true",
                f"--args.all.server.external-rbac-service={RBAC_SERVICE_GATEWAY}",
            ]
            if self.is_rbac_cache_supported():
                rbac_cache_item_lifetime = 5
                rbac_cache_item_lifetime_parameter = "--args.all.server.rbac-cache-item-lifetime"
                if not more_opts:
                    rbac_options.append(f"{rbac_cache_item_lifetime_parameter}={rbac_cache_item_lifetime}")
                if more_opts and not any([param.startswith(rbac_cache_item_lifetime_parameter) for param in more_opts]):
                    rbac_options.append(f"{rbac_cache_item_lifetime_parameter}={rbac_cache_item_lifetime}")
                self.rbac_cache_supported = True
            if self.cfg.ssl and not self.cfg.use_auto_certs:
                self.create_tls_ca_cert()
                tls_keyfile = self.cert_dir / Path("single") / "tls.keyfile"
                self.cert_op(
                    [
                        "tls",
                        "keyfile",
                        "--cacert=" + str(self.certificate_auth["cert"]),
                        "--cakey=" + str(self.certificate_auth["key"]),
                        "--keyfile=" + str(tls_keyfile),
                        "--host=" + self.cfg.publicip,
                        "--host=localhost",
                    ]
                )
                more_opts.append(f"--ssl.keyfile={tls_keyfile}")
            more_opts.extend(rbac_options)
            self.starter_instance = StarterManager(
                self.cfg,
                self.is_foxx_supported,
                self.basedir,
                "single",
                mode="single",
                port=8528,
                expect_instances=[InstanceType.SINGLE],
                jwt_str="single_rbac",
                moreopts=more_opts,
            )
            self.starter_instance.is_leader = True
            self.starter_instance.passvoid = self.passvoid

    def starter_run_impl(self):
        if not self.is_rbac_supported():
            super().starter_run_impl()
        else:
            self.starter_instance.run_starter()
            self.starter_instance.detect_instances()
            self.starter_instance.detect_instance_pids()
            self.starter_instances = [
                self.starter_instance,
            ]

    def finish_setup_impl(self):
        if not self.is_rbac_supported():
            super().finish_setup_impl()
        else:
            self.set_frontend_instances()
            self.makedata_instances.append(self.starter_instance)
            self.rbh.start_operator_services(self.get_fe_url())
            RBACHelper.create_rbac_admin_user(self.username, self.passvoid, self.get_fe_url(), self.su_token)

    @step
    def test_setup_impl(self):
        if not self.is_rbac_supported():
            super().test_setup_impl()
        else:
            logging.info("testing the single server setup")
            lh.subsection("single server - check test data", "-")
            logging.info("Single setup successfully finished!")

    @step
    def shutdown_impl(self):
        if self.is_rbac_supported():
            print("stopping the operator services...")
            self.rbh.stop_operator_services()
            os.environ.pop("RBAC_ADMIN_USER", None)
        ret = self.starter_instance.terminate_instance()
        pslist = get_all_processes(False)
        if len(pslist) > 0:
            print("Not all processes terminated! [%s]" % str(pslist))
        logging.info("test ended")
        return ret

    def set_selenium_instances(self):
        """set instances in selenium runner"""
        if not self.is_rbac_supported():
            super().set_selenium_instances()
        else:
            pass

    def get_fe_url(self):
        fe_instance = [instance for instance in self.starter_instance.all_instances if instance.is_frontend()][0]
        return self.starter_instance.get_http_protocol() + "://" + fe_instance.get_public_plain_url()

    def is_rbac_supported(self):
        arango_versions = self.get_versions_concerned()
        if len(arango_versions) > 1 and self.installer_type in ["DEB", "RPM"]:
            return False
        return all([version >= ARANGO_WITH_RBAC_MIN_VERSION for version in arango_versions])

    def is_rbac_cache_supported(self):
        current_version = semver.VersionInfo.parse(self.cfg.version)
        if current_version.prerelease and not str(current_version.prerelease).startswith("nightly"):
            return False
        return current_version.finalize_version() >= ARANGO_WITH_RBAC_CACHE_MIN_VERSION
