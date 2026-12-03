#!/usr/bin/env python
""" launch and manage an RBAC-enabled arango cluster deployment using the starter"""
import copy
import logging
from pathlib import Path
import time
import os

import semver

from reporting.reporting_utils import step
import tools.loghelper as lh
from tools.asciiprint import print_progress as progress
from tools.timestamp import timestamp
from tools.interact import prompt_user

from arangodb.instance import InstanceType
from arangodb.installers import RunProperties
from arangodb.installers.depvar import RunnerProperties
from arangodb.starter.manager import StarterManager
from arangodb.starter.deployments.runner import Runner
from arangodb.starter.deployments.cluster import Cluster
from arangodb.starter.deployments.cluster import remove_node_x_from_json

from api_tests.test_suites.api_test_suite import APITestSuite

from operator_integration_tests.helpers.rbac_helper import RBAC_SERVICE_GATEWAY
from operator_integration_tests.helpers.rbac_helper import RBACHelper
from operator_integration_tests.helpers.rbac_helper import if_rbac_supported

more_nodes_supported_starter = [
    [semver.VersionInfo.parse("3.11.8-99"), semver.VersionInfo.parse("3.11.99")],
    [semver.VersionInfo.parse("3.11.99"), semver.VersionInfo.parse("3.12.99")],
]


class ClusterRBAC(Cluster):
    """this launches a cluster setup"""

    # pylint: disable=too-many-arguments disable=too-many-instance-attributes, disable=too-many-locals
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
        name = "CLUSTER_RBAC" if not rp.force_one_shard else "FORCED_ONESHARD_CLUSTER_RBAC"
        Runner.__init__(
            self,
            runner_type,
            abort_on_error,
            installer_set,
            RunnerProperties(rp, name, 400, 600, True, 6),
            selenium,
            selenium_driver_args,
            selenium_include_suites,
        )
        self.starter_instances = []
        self.jwtdatastr = str(timestamp())
        self.create_test_collection = ""
        self.min_replication_factor = 2
        if self.props.cluster_nodes > 3:
            ver_found = 0
            versions = self.get_versions_concerned()
            for ver_pair in more_nodes_supported_starter:
                for version in versions:
                    if ver_pair[0] <= version < ver_pair[1]:
                        ver_found += 1
            if ver_found < len(versions):
                print("One deployment doesn't support starters with more nodes!")
                self.props.cluster_nodes = 3
        self.backup_instance_count = self.props.cluster_nodes
        # instantiate RBACHelper and do RBAC related setup
        self.rbh = RBACHelper(self.cfg.base_test_dir)
        self.rbh.create_jwt_folder_and_secret()
        self.rbh.provision_operator()
        self.su_token = self.rbh.generate_su_token()
        self.username = "admin"
        self.passvoid = self.username
        os.environ["RBAC_ADMIN_USER"] = self.username

    @if_rbac_supported
    def starter_prepare_env_impl(self, sm=None, more_opts=None):
        # pylint: disable=invalid-name
        if more_opts is None:
            more_opts = []

        def add_starter(name, port, opts, sm, hasAgency):
            agencyInstance = []
            if hasAgency:
                agencyInstance = [InstanceType.AGENT]
            if sm is None:
                sm = StarterManager
            self.starter_instances.append(
                sm(
                    self.cfg,
                    self.is_foxx_supported,
                    self.basedir,
                    name,
                    mode="cluster",
                    jwt_str="cluster_rbac",
                    port=port,
                    expect_instances=agencyInstance
                    + [
                        InstanceType.COORDINATOR,
                        InstanceType.DBSERVER,
                    ],
                    moreopts=opts + more_opts,
                )
            )

        self.create_test_collection = (
            "create test collection",
            """
                db._create("testCollection",  { numberOfShards: 6, replicationFactor: 2});
                db.testCollection.save({test: "document"})
            """,
        )
        common_opts = []
        if self.props.replication2:
            common_opts += [
                "--dbservers.database.default-replication-version=2",
                "--coordinators.database.default-replication-version=2",
                "--args.all.log.level=replication2=debug",
                "--args.all.log.level=rep-state=debug",
            ]
        if self.props.force_one_shard:
            common_opts += ["--coordinators.cluster.force-one-shard=true", "--dbservers.cluster.force-one-shard=true"]
        else:
            common_opts += ["--args.all.cluster.default-replication-factor=2"]
        node_opts = []
        if self.cfg.ssl and not self.cfg.use_auto_certs:
            self.create_tls_ca_cert()
        port = 8528
        count = 0
        # rbac options
        rbac_options = [
            "--args.all.server.rest-server=true",
            "--args.all.server.harden=true",
            f"--args.all.server.external-rbac-service={RBAC_SERVICE_GATEWAY}",
        ]
        common_opts.extend(rbac_options)
        # we need 2 additional nodes for hotbackup testing
        full_node_count = self.props.cluster_nodes
        # TODO BTS-2427: + 2 if self.hot_backup else self.props.cluster_nodes
        for this_node in list(range(1, full_node_count + 1)):
            node = []
            node_opts.append(node)
            if this_node != 1:
                node += ["--starter.join", "127.0.0.1:8528"]
            if self.cfg.ssl and not self.cfg.use_auto_certs:
                node_tls_keyfile = self.cert_dir / Path(f"node{this_node}") / "tls.keyfile"
                self.generate_keyfile(node_tls_keyfile)
                node.append(f"--ssl.keyfile={node_tls_keyfile}")
            add_starter(f"node{this_node}", port, node + common_opts, sm, count < 3)
            port += 10
            count += 1
        for instance in self.starter_instances:
            instance.is_leader = True
            instance.passvoid = self.passvoid

    @if_rbac_supported
    def starter_run_impl(self):
        lh.subsection("instance setup")
        for manager in self.starter_instances[: self.props.cluster_nodes]:
            logging.info("Spawning instance")
            manager.run_starter()

        logging.info("waiting for the starters to become alive")
        not_running = self.get_running_starters()  # This is a explicit copy
        count = 0
        while not_running:
            logging.debug("waiting for mananger with logfile:" + str(not_running[-1].log_file))
            if not_running[-1].is_instance_up():
                not_running.pop()
            progress(".")
            time.sleep(1)
            count += 1
            if count > 120:
                raise Exception("Cluster installation didn't come up in two minutes!")

        logging.info("waiting for the cluster instances to become alive")
        for node in self.get_running_starters():
            node.detect_instances()
            node.detect_instance_pids()

        logging.info("instances are ready - JWT: " + self.starter_instances[0].get_jwt_header())

    @if_rbac_supported
    def finish_setup_impl(self):
        self.makedata_instances = self.get_running_starters()
        self.set_frontend_instances()
        self.rbh.start_operator_services(self.get_fe_url())
        RBACHelper.create_rbac_admin_user(self.username, self.passvoid, self.get_fe_url(), self.su_token)

    @if_rbac_supported
    def test_setup_impl(self):
        pass

    @if_rbac_supported
    def after_makedata_check(self):
        super().after_makedata_check()

    @if_rbac_supported
    def wait_for_restore_impl(self, backup_starter):
        super().wait_for_restore_impl(backup_starter)

    @if_rbac_supported
    def upgrade_arangod_version_impl(self):
        """rolling upgrade this installation"""
        super().upgrade_arangod_version_impl()

    @if_rbac_supported
    def upgrade_arangod_version_manual_impl(self):
        """manual upgrade this installation"""
        super().upgrade_arangod_version_manual_impl()

    @if_rbac_supported
    def downgrade_arangod_version_manual_impl(self):
        """manual upgrade this installation"""
        pass

    def _jam_launch_unauthenticated_starter(self):
        moreopts = ["--starter.join", "127.0.0.1:8528"]
        curr_cfg = {}
        if self.new_cfg is not None:
            curr_cfg = copy.deepcopy(self.new_cfg)
        else:
            curr_cfg = copy.deepcopy(self.cfg)

        if curr_cfg.ssl and not curr_cfg.use_auto_certs:
            keyfile = self.cert_dir / Path("nodeX") / "tls.keyfile"
            self.generate_keyfile(keyfile)
            moreopts.append(f"--ssl.keyfile={keyfile}")
        dead_instance = StarterManager(
            curr_cfg,
            self.is_foxx_supported,
            Path("CLUSTER"),
            "nodeX",
            mode="cluster",
            jwt_str=None,
            expect_instances=[
                InstanceType.AGENT,
                InstanceType.COORDINATOR,
                InstanceType.DBSERVER,
            ],
            moreopts=moreopts,
        )
        dead_instance.run_starter(expect_to_fail=True)

    @step
    @if_rbac_supported
    def jam_attempt_impl(self):
        super().jam_attempt_impl()

    @if_rbac_supported
    def shutdown_impl(self):
        print("stopping the operator services...")
        self.rbh.stop_operator_services()
        os.environ.pop("RBAC_ADMIN_USER", None)
        ret = False
        for node in self.get_running_starters():
            ret = ret or node.terminate_instance()
        logging.info("test ended")
        return ret

    def before_backup_impl(self):
        pass

    def after_backup_impl(self):
        super().after_backup_impl()

    def before_backup_create_impl(self):
        pass

    def after_backup_create_impl(self):
        pass

    def set_selenium_instances(self):
        """set instances in selenium runner"""
        pass

    @if_rbac_supported
    def run_api_tests_impl(self):
        super().run_api_tests_impl()

    @step
    @if_rbac_supported
    def remove_starter_dbserver(self, starter):
        """remove dbserver managed by given starter from cluster"""
        super().remove_starter_dbserver(starter)

    @step
    @if_rbac_supported
    def test_hotbackup_after_upgrade_impl(self):
        """test hotbackup after upgrade: cluster"""
        super().test_hotbackup_after_upgrade_impl()

    def get_fe_url(self):
        fe_instance = [instance for instance in self.starter_instances[0].all_instances if instance.is_frontend()][0]
        return self.starter_instances[0].get_http_protocol() + "://" + fe_instance.get_public_plain_url()
