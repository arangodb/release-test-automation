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

more_nodes_supported_starter = [
    [semver.VersionInfo.parse("3.11.8-99"), semver.VersionInfo.parse("3.11.99")],
    [semver.VersionInfo.parse("3.11.99"), semver.VersionInfo.parse("3.12.99")],
]

ARANGO_WITH_RBAC_MIN_VERSION = semver.VersionInfo.parse("3.12.11")
ARANGO_WITH_RBAC_CACHE_MIN_VERSION = semver.VersionInfo.parse("3.12.15")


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

    def starter_prepare_env_impl(self, sm=None, more_opts=None):
        # pylint: disable=invalid-name
        if not self.is_rbac_supported():
            super().starter_prepare_env_impl(sm, more_opts)
        else:
            os.environ["RBAC_ADMIN_USER"] = self.username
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
                common_opts += [
                    "--coordinators.cluster.force-one-shard=true",
                    "--dbservers.cluster.force-one-shard=true",
                ]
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
            if self.is_rbac_cache_supported():
                rbac_cache_item_lifetime = 5
                rbac_cache_item_lifetime_parameter = "--args.all.server.rbac-cache-item-lifetime"
                if not more_opts:
                    rbac_options.append(f"{rbac_cache_item_lifetime_parameter}={rbac_cache_item_lifetime}")
                if more_opts and not any([param.startswith(rbac_cache_item_lifetime_parameter) for param in more_opts]):
                    rbac_options.append(f"{rbac_cache_item_lifetime_parameter}={rbac_cache_item_lifetime}")
                self.rbac_cache_supported = True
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

    def starter_run_impl(self):
        if not self.is_rbac_supported():
            super().starter_run_impl()
        else:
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

    def finish_setup_impl(self):
        if not self.is_rbac_supported():
            super().finish_setup_impl()
        else:
            self.makedata_instances = self.get_running_starters()
            self.set_frontend_instances()
            self.rbh.start_operator_services(self.get_fe_url())
            RBACHelper.create_rbac_admin_user(self.username, self.passvoid, self.get_fe_url(), self.su_token)

    def test_setup_impl(self):
        pass

    def downgrade_arangod_version_manual_impl(self):
        """manual upgrade this installation"""
        if not self.is_rbac_supported():
            super().downgrade_arangod_version_manual_impl()
        else:
            pass

    def shutdown_impl(self):
        if self.is_rbac_supported():
            print("stopping the operator services...")
            self.rbh.stop_operator_services()
            os.environ.pop("RBAC_ADMIN_USER", None)
        ret = False
        for node in self.get_running_starters():
            ret = ret or node.terminate_instance()
        logging.info("test ended")
        return ret

    def set_selenium_instances(self):
        """set instances in selenium runner"""
        if not self.is_rbac_supported():
            super().set_selenium_instances()
        else:
            pass

    def get_fe_url(self):
        fe_instance = [instance for instance in self.starter_instances[0].all_instances if instance.is_frontend()][0]
        return self.starter_instances[0].get_http_protocol() + "://" + fe_instance.get_public_plain_url()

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
