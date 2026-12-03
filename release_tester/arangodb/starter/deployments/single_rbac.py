#!/usr/bin/env python
""" launch and manage an arango deployment using the starter"""
import logging
import os
from pathlib import Path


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
from operator_integration_tests.helpers.rbac_helper import if_rbac_supported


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
        # instantiate RBACHelper and do RBAC related setup
        self.rbh = RBACHelper(self.cfg.base_test_dir)
        self.rbh.create_jwt_folder_and_secret()
        self.rbh.provision_operator()
        self.su_token = self.rbh.generate_su_token()
        self.username = "admin"
        self.passvoid = self.username
        os.environ["RBAC_ADMIN_USER"] = self.username

    @if_rbac_supported
    def starter_prepare_env_impl(self, more_opts=None):
        if more_opts is None:
            more_opts = []
        rbac_options = [
            "--args.all.server.rest-server=true",
            "--args.all.server.harden=true",
            f"--args.all.server.external-rbac-service={RBAC_SERVICE_GATEWAY}",
        ]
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

    @if_rbac_supported
    def starter_run_impl(self):
        self.starter_instance.run_starter()
        self.starter_instance.detect_instances()
        self.starter_instance.detect_instance_pids()
        self.starter_instances = [
            self.starter_instance,
        ]

    @if_rbac_supported
    def finish_setup_impl(self):
        # finish setup by starting the replications
        self.set_frontend_instances()
        self.makedata_instances.append(self.starter_instance)
        self.rbh.start_operator_services(self.get_fe_url())
        RBACHelper.create_rbac_admin_user(self.username, self.passvoid, self.get_fe_url(), self.su_token)

    @step
    @if_rbac_supported
    def test_setup_impl(self):
        logging.info("testing the single server setup")
        lh.subsection("single server - check test data", "-")
        logging.info("Single setup successfully finished!")

    @step
    @if_rbac_supported
    def upgrade_arangod_version_impl(self):
        """rolling upgrade this installation"""
        super().upgrade_arangod_version_impl()

    @if_rbac_supported
    def wait_for_restore_impl(self, backup_starter):
        super().wait_for_restore_impl(backup_starter)

    @step
    @if_rbac_supported
    def upgrade_arangod_version_manual_impl(self):
        super().upgrade_arangod_version_manual_impl()

    @step
    @if_rbac_supported
    def jam_attempt_impl(self):
        super().jam_attempt_impl()

    @step
    @if_rbac_supported
    def shutdown_impl(self):
        print("stopping the operator services...")
        self.rbh.stop_operator_services()
        os.environ.pop("RBAC_ADMIN_USER", None)
        ret = self.starter_instance.terminate_instance()
        pslist = get_all_processes(False)
        if len(pslist) > 0:
            print("Not all processes terminated! [%s]" % str(pslist))
        logging.info("test ended")
        return ret

    @if_rbac_supported
    def after_backup_impl(self):
        """nothing to see here"""
        super().after_backup_impl()

    def set_selenium_instances(self):
        """set instances in selenium runner"""
        pass

    @if_rbac_supported
    def run_api_tests_impl(self):
        super().run_api_tests_impl()

    def get_fe_url(self):
        fe_instance = [instance for instance in self.starter_instance.all_instances if instance.is_frontend()][0]
        return self.starter_instance.get_http_protocol() + "://" + fe_instance.get_public_plain_url()
