""" RBAC and operator tools helper class """

import json
import hmac
import hashlib
import base64
import requests
import platform
import subprocess
import shlex
import os
import secrets

import semver

from time import sleep
from pathlib import Path

from reporting.reporting_utils import step

OPERATOR_TOOL_NAME = "arangodb_operator"
OPERATOR_INTEGRATION_TOOL_NAME = "arangodb_operator_integration"
OPERATOR_IMAGE_NAME = "kube-operator:rta"
SUPPORTED_OS = "Linux"
ARM64_MACHINE_NAMES = ["arm64", "aarch64"]
AMD64_MACHINE_NAME = "amd64"
REQUEST_TIMEOUT = 60

SIDECAR_AUTH_MODE = "central-permissive"
SIDECAR_GRPC = "127.0.0.1:8109"
SIDECAR_GATEWAY = "127.0.0.1:8108"
SIDECAR_HEALTH = "127.0.0.1:8107"

DEFAULT_RBAC_SERVICE_GATEWAY = "http://127.0.0.1:9192"
RBAC_SERVICE_GATEWAY = os.environ.get("RBAC_SERVICE_GATEWAY", DEFAULT_RBAC_SERVICE_GATEWAY)
INTEGRATION_SVC_MODE = "central"
INTEGRATION_GATEWAY = RBAC_SERVICE_GATEWAY.split("//")[-1]
INTEGRATION_GRPC = "127.0.0.1:9092"

RBAC_SERVICE_START_DELAY = 5

JWT_DIR = "jwt"
OPERATOR_DIR = "operator"
USER_TYPES = ["superuser", "user"]

HTTP_OK_CODES = [200, 201, 202]

ARANGO_RBAC_VERSION = semver.VersionInfo.parse("3.12.11")


def if_rbac_supported(func):
    def wrapper(self, *args, **kwargs):
        if all([version >= ARANGO_RBAC_VERSION for version in self.get_versions_concerned()]):
            return func(self, *args, **kwargs)
        else:
            print("One or both versions has/have no RBAC support!")
            return None

    return wrapper


class RBACHelper:
    def __init__(self, test_dir_path):
        self.jwt_dir_path = test_dir_path / JWT_DIR
        self.jwt_secret_path = f"{self.jwt_dir_path / '-'}"
        self.operator_dir_path = test_dir_path / OPERATOR_DIR
        self.sidecar_tool_path = f"{self.operator_dir_path}/{OPERATOR_TOOL_NAME}"
        self.integration_tool_path = f"{self.operator_dir_path}/{OPERATOR_INTEGRATION_TOOL_NAME}"
        self.auth_integration_svc = None
        self.auth_sidecar = None
        self.sidecar_url = f"http://{SIDECAR_GATEWAY}"
        self.integration_url = f"http://{INTEGRATION_GATEWAY}"

    @staticmethod
    def b64u(b: bytes) -> str:
        return base64.urlsafe_b64encode(b).rstrip(b"=").decode()

    @staticmethod
    def sign(secret: bytes, header: dict, payload: dict) -> str:
        h = RBACHelper.b64u(json.dumps(header, separators=(",", ":")).encode())
        p = RBACHelper.b64u(json.dumps(payload, separators=(",", ":")).encode())
        signing_input = f"{h}.{p}".encode()
        sig = hmac.new(secret, signing_input, hashlib.sha256).digest()
        return f"{h}.{p}.{RBACHelper.b64u(sig)}"

    @staticmethod
    def run_command(command):
        return subprocess.Popen(shlex.split(command), text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    @staticmethod
    def delay_execution(delay=RBAC_SERVICE_START_DELAY):
        sleep(delay)

    @staticmethod
    def build_operator(operator_dir_path):
        """builds operator in container and copies binaries to specified folder"""
        tool_path = f"{operator_dir_path}/{OPERATOR_TOOL_NAME}"
        if not Path(tool_path).exists():
            print("arangodb operator binaries were not found locally - we need to build them...")
            latest_release_url = "https://api.github.com/repos/arangodb/kube-arangodb/releases/latest"
            release_data = requests.get(latest_release_url, timeout=REQUEST_TIMEOUT).json()
            operator_version = release_data["tarball_url"].split("/")[-1]
            print(f"latest operator release is '{operator_version}'")
            current_machine = (
                ARM64_MACHINE_NAMES[0] if platform.machine().lower() in ARM64_MACHINE_NAMES else AMD64_MACHINE_NAME
            )
            make_target = "bin" if current_machine == AMD64_MACHINE_NAME else "bin-all"
            docker_file = "ci.Dockerfile" if "JOB_NAME" in os.environ else "local.Dockerfile"
            docker_build_args = [
                f"--file={docker_file}",
                "--network=host",
                f"--build-arg USERNAME=$(whoami)",
                f"--build-arg OPERATOR_VER={operator_version}",
                f"-t {OPERATOR_IMAGE_NAME} .",
            ]
            docker_build_command = f"docker build {' '.join(docker_build_args)}"
            print("building the operator image...")
            subprocess.run(
                docker_build_command,
                shell=True,
                cwd=f"{Path(__file__).parent.parent.resolve()}/operator_docker/",
                capture_output=True,
                text=True,
            )
            docker_run_args = ["--network=host", f"-e COMMAND={make_target}", f"{OPERATOR_IMAGE_NAME}"]
            docker_run_command = f"docker run {' '.join(docker_run_args)}"
            print("building the operator in container...")
            subprocess.run(docker_run_command, shell=True, capture_output=True, text=True)
            print(f"copying the operator binaries from container to '{operator_dir_path}' dir...")
            docker_cp_path = (
                f"$(docker ps -alq):/app/kube-arangodb-{operator_version}/bin/{SUPPORTED_OS.lower()}/{current_machine}/"
            )
            docker_cp_command_1 = f"docker cp {docker_cp_path}{OPERATOR_TOOL_NAME} {operator_dir_path}"
            subprocess.run(docker_cp_command_1, shell=True)
            docker_cp_command_2 = f"docker cp {docker_cp_path}{OPERATOR_INTEGRATION_TOOL_NAME} {operator_dir_path}"
            subprocess.run(docker_cp_command_2, shell=True)

    def create_jwt_folder_and_secret(self):
        if not Path(self.jwt_dir_path).exists():
            self.jwt_dir_path.mkdir(parents=False, exist_ok=True)
        jwt_secret_path = self.jwt_dir_path / "-"
        if not Path(jwt_secret_path).exists():
            with open(jwt_secret_path, "w") as f:
                f.write(secrets.token_hex(32))

    def provision_operator(self):
        if not Path(self.operator_dir_path).exists():
            self.operator_dir_path.mkdir(parents=False, exist_ok=True)
        self.download_or_build_operator()

    def download_or_build_operator(self):
        """downloads operator platform tool for the current platform"""
        operator_path = f"{self.operator_dir_path}/{OPERATOR_TOOL_NAME}"
        operator_integration_path = f"{self.operator_dir_path}/{OPERATOR_INTEGRATION_TOOL_NAME}"
        if not Path(operator_path).exists() and not Path(operator_integration_path).exists():
            print("arangodb operator binaries were not found locally - we need to download and/or build them...")
            latest_release_url = "https://api.github.com/repos/arangodb/kube-arangodb/releases/latest"
            release_data = requests.get(latest_release_url, timeout=REQUEST_TIMEOUT).json()
            operator_version = release_data["tarball_url"].split("/")[-1]
            print(f"latest operator release is '{operator_version}'")
            current_machine = (
                ARM64_MACHINE_NAMES[0] if platform.machine().lower() in ARM64_MACHINE_NAMES else AMD64_MACHINE_NAME
            )
            for operator_tool in [OPERATOR_TOOL_NAME, OPERATOR_INTEGRATION_TOOL_NAME]:
                asset_name = f"{operator_tool}_{SUPPORTED_OS.lower()}_{current_machine}"
                download_url = [
                    asset["browser_download_url"] for asset in release_data["assets"] if asset["name"] == asset_name
                ]
                if len(download_url) > 0:
                    response = requests.get(download_url[0], stream=True, timeout=REQUEST_TIMEOUT)
                    with open(f"{self.operator_dir_path}/{operator_tool}", "wb") as f:
                        for chunk in response.iter_content(chunk_size=1024):
                            f.write(chunk)
                    # ensure operator binary is executable
                    command = f"chmod +x {self.operator_dir_path}/{operator_tool}"
                    RBACHelper.run_command(command)
            # if arangodb_operator wasn't downloaded we need to build it
            if not Path(operator_path).exists():
                docker_create_args = [
                    f"public.ecr.aws/arangodb-ci/release/cache/arangodb/kube-arangodb-enterprise:{operator_version}",
                ]
                docker_create_command = f"docker create {' '.join(docker_create_args)}"
                print("creating the operator container...")
                subprocess.run(
                    docker_create_command,
                    shell=True,
                    capture_output=True,
                    text=True,
                )
                print(f"copying the operator binary from container to '{self.operator_dir_path}' dir...")
                docker_cp_path = "$(docker ps -alq):/usr/bin/arangodb_operator"
                docker_cp_command = f"docker cp {docker_cp_path} {self.operator_dir_path}"
                subprocess.run(docker_cp_command, shell=True)

    @step
    def start_operator_services(self, arangod_url):
        sidecar_args = [
            f'--arangodb.endpoint="{arangod_url}"',
            f'--sidecar.auth="{self.jwt_dir_path}"',
            f'--sidecar.auth.mode="{SIDECAR_AUTH_MODE}"',
            f'--sidecar.address="{SIDECAR_GRPC}"',
            f'--sidecar.gateway.address="{SIDECAR_GATEWAY}"',
            f'--sidecar.health.address="{SIDECAR_HEALTH}"',
            f"--sidecar.unix.enabled=false",
            f'--log.level="trace"',
        ]
        start_sidecar_command = f'{self.sidecar_tool_path} sidecar {" ".join(sidecar_args)}'
        print("starting the authorization sidecar...")
        self.auth_sidecar = RBACHelper.run_command(start_sidecar_command)
        RBACHelper.delay_execution()
        print("starting the authorization integration service...")
        os.environ["CENTRAL_INTEGRATION_SERVICE_ADDRESS"] = SIDECAR_GRPC
        integration_service_args = [
            f'--database.auth="{self.jwt_dir_path}"',
            "--integration.authorization.v1",
            f'--integration.authorization.v1.type="{INTEGRATION_SVC_MODE}"',
            "--integration.authentication.v1",
            f'--integration.authentication.v1.path="{self.jwt_dir_path}"',
            f'--services.address="{INTEGRATION_GRPC}"',
            f'--services.gateway.address="{INTEGRATION_GATEWAY}"',
        ]
        start_integration_svc_command = f'{self.integration_tool_path} {" ".join(integration_service_args)}'
        self.auth_integration_svc = RBACHelper.run_command(start_integration_svc_command)
        RBACHelper.delay_execution()

    def _generate_token(self, user_type, user_name=""):
        header = {"alg": "HS256", "typ": "JWT"}
        if user_type == USER_TYPES[0]:
            payload = {"iss": "arangodb", "server_id": "test"}
        else:
            payload = {"iss": "arangodb", "preferred_username": user_name}
        with open(self.jwt_secret_path, "rb") as secret_file:
            return RBACHelper.sign(secret_file.read(), header, payload)

    def generate_su_token(self):
        return self._generate_token(USER_TYPES[0])

    def generate_user_token(self, user_name):
        return self._generate_token(USER_TYPES[1], user_name)

    @staticmethod
    def create_rbac_admin_user(user_name, password, arangod_url, su_token):
        print("creating rbac admin user...")
        response_codes = []
        resp = requests.post(
            f"{arangod_url}/_api/user",
            headers={"Authorization": f"Bearer {su_token}", "Content-Type": "application/json"},
            data='{"user":"' + user_name + '", "passwd":"' + password + '"}',
        )
        response_codes.append(resp.status_code)
        resp = requests.post(
            f"http://{SIDECAR_GATEWAY}/_management/permissions/policy/admin",
            headers={"Authorization": f"Bearer {su_token}"},
            json={"item": {"statements": [{"effect": "Allow", "actions": ["*"], "resources": ["*"]}]}},
        )
        response_codes.append(resp.status_code)
        resp = requests.post(
            f"http://{SIDECAR_GATEWAY}/_management/permissions/role/admin",
            headers={"Authorization": f"Bearer {su_token}"},
            json={"item": {"policies": ["admin"]}},
        )
        response_codes.append(resp.status_code)
        resp = requests.post(
            f"http://{SIDECAR_GATEWAY}/_management/permissions/user/{user_name}/role/admin",
            headers={"Authorization": f"Bearer {su_token}"},
            json={"scope": {"statements": [{"effect": "Allow", "actions": ["*"], "resources": ["*"]}]}},
        )
        response_codes.append(resp.status_code)
        rbac_admin_user_creation_ok = all([code in HTTP_OK_CODES for code in response_codes])
        print(
            f"{'rbac admin user created successfully...' if rbac_admin_user_creation_ok else 'error creating rbac admin user !!!'}"
        )

    def stop_operator_services(self):
        self.auth_sidecar.terminate()
        self.auth_integration_svc.terminate()
