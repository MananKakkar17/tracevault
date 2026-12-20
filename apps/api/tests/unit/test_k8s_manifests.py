"""The Kubernetes files: safe settings, consistent names, and no drift from the app's settings."""

import re
from pathlib import Path

import pytest
import yaml

from tracevault.core.settings import Settings

K8S = Path(__file__).resolve().parents[4] / "infra" / "k8s"
FIELDS = {name.upper() for name in Settings.model_fields}


def load(name: str) -> dict:
    return yaml.safe_load((K8S / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def deployment() -> dict:
    return load("deployment.yaml")


@pytest.fixture(scope="module")
def pod(deployment) -> dict:
    return deployment["spec"]["template"]["spec"]


@pytest.fixture(scope="module")
def container(pod) -> dict:
    (only,) = pod["containers"]
    return only


def test_every_file_in_the_kustomization_exists_and_parses():
    kustomization = load("kustomization.yaml")
    for name in kustomization["resources"]:
        assert load(name)["kind"] in {"Namespace", "ConfigMap", "Deployment", "Service"}


def test_the_pod_does_not_run_as_root_and_cannot_gain_power(pod, container):
    assert pod["securityContext"]["runAsNonRoot"] is True
    assert pod["securityContext"]["runAsUser"] == 10001, "matches the user in the Dockerfile"
    assert pod["securityContext"]["seccompProfile"]["type"] == "RuntimeDefault"
    assert pod["automountServiceAccountToken"] is False
    context = container["securityContext"]
    assert context["allowPrivilegeEscalation"] is False
    assert context["readOnlyRootFilesystem"] is True
    assert context["capabilities"]["drop"] == ["ALL"]


def test_the_dockerfile_creates_that_same_user():
    dockerfile = (K8S.parents[1] / "Dockerfile").read_text(encoding="utf-8")
    assert "--uid 10001" in dockerfile and "USER app" in dockerfile


def test_memory_is_limited_to_what_the_free_host_gives(container):
    resources = container["resources"]
    assert resources["limits"]["memory"] == "512Mi"
    assert "cpu" not in resources["limits"], "a CPU limit would slow start-up for no gain"


def test_the_image_is_never_latest(container):
    image = container["image"]
    assert ":" in image and not image.endswith(":latest")


def test_the_probes_use_real_routes_and_a_named_port(container):
    assert container["ports"][0] == {"name": "http", "containerPort": 8000}
    for probe, path in [
        ("startupProbe", "/api/health"),
        ("readinessProbe", "/api/ready"),
        ("livenessProbe", "/api/health"),
    ]:
        assert container[probe]["httpGet"] == {"path": path, "port": "http"}


def test_readiness_checks_dependencies_but_liveness_does_not(container):
    """A database outage must stop traffic, not restart a healthy process in a loop."""
    assert container["readinessProbe"]["httpGet"]["path"] == "/api/ready"
    assert container["livenessProbe"]["httpGet"]["path"] == "/api/health"


def test_start_up_gets_enough_time_to_load_the_model(container):
    probe = container["startupProbe"]
    assert probe["periodSeconds"] * probe["failureThreshold"] >= 120


def test_the_service_selects_the_pods_and_points_at_the_named_port(deployment):
    service = load("service.yaml")
    labels = deployment["spec"]["template"]["metadata"]["labels"]
    assert service["spec"]["selector"].items() <= labels.items()
    assert deployment["spec"]["selector"]["matchLabels"].items() <= labels.items()
    assert service["spec"]["ports"][0]["targetPort"] == "http"


def test_one_copy_only_because_the_limits_are_counted_in_memory(deployment):
    assert deployment["spec"]["replicas"] == 1
    assert deployment["spec"]["strategy"]["rollingUpdate"]["maxUnavailable"] == 0


def test_the_pod_reads_its_settings_from_the_config_and_the_secret(container):
    sources = {next(iter(ref)) for ref in container["envFrom"]}
    assert sources == {"configMapRef", "secretRef"}


def test_every_name_in_the_config_and_secret_is_a_real_setting():
    assert set(load("configmap.yaml")["data"]) <= FIELDS
    assert set(load("secret.example.yaml")["stringData"]) <= FIELDS
    script = (K8S / "create-secret.ps1").read_text(encoding="utf-8")
    quoted = set(re.findall(r'"([A-Z][A-Z0-9_]+)"', script))
    assert quoted and quoted <= FIELDS


def test_the_config_values_are_strings_as_kubernetes_requires():
    assert all(isinstance(v, str) for v in load("configmap.yaml")["data"].values())


def test_the_example_secret_holds_only_placeholders_and_is_not_applied():
    assert "secret.example.yaml" not in load("kustomization.yaml")["resources"]
    values = list(load("secret.example.yaml")["stringData"].values())
    assert all(v.startswith("replace-me") for v in values)


def test_the_secret_script_never_prints_a_value():
    script = (K8S / "create-secret.ps1").read_text(encoding="utf-8")
    assert "Write-Host" in script and "Write-Output" not in script
    assert script.count("Write-Host") == 1 and "values were not printed" in script
    assert "Remove-Item $temp" in script, "the temporary file is always deleted"


def test_the_optional_policy_allows_only_the_web_port_in():
    policy = yaml.safe_load((K8S / "optional" / "networkpolicy.yaml").read_text(encoding="utf-8"))
    assert policy["spec"]["ingress"] == [{"ports": [{"port": 8000}]}]
