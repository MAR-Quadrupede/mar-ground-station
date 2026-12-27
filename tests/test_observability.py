import importlib.util
import pathlib
import subprocess

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
OBS_DIR = REPO_ROOT / "observability"


def _load_dashboard_builder():
    spec = importlib.util.spec_from_file_location("build_dashboard", OBS_DIR / "build-dashboard.py")
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_observability_yaml_files_present_and_well_formed():
    expected = {
        "prometheus.yml": ("scrape_configs:", "rover-federation", '{job="rpi5-node-exporter"}', '{job="rover-workloads"}'),
        "alerts.yml": ("groups:", "RoverMetricsUnavailable", "RoverDeploymentDegraded"),
        "alertmanager.yml": ("route:", "receivers:", "inhibit_rules:"),
        "grafana-datasource.yml": ("datasources:", "mar-prometheus", "http://127.0.0.1:9090"),
        "grafana-dashboards.yml": ("providers:", "/var/lib/grafana/mar-dashboards"),
    }
    for name, markers in expected.items():
        text = (OBS_DIR / name).read_text(encoding="utf-8")
        assert "\t" not in text, f"{name} must not contain tabs"
        for marker in markers:
            assert marker in text, f"{name} missing expected config key {marker}"


def test_grafana_dashboard_structure_and_unique_ids():
    builder = _load_dashboard_builder()
    dash = builder.build_dashboard()
    assert dash["uid"] == "mar-field"
    panels = dash["panels"]
    assert len(panels) >= 8
    ids = [p["id"] for p in panels]
    assert len(ids) == len(set(ids)), "Panel IDs must be unique"
    for panel in panels:
        assert panel["datasource"]["uid"] == "mar-prometheus"
        assert panel["targets"], f"Panel {panel['title']} has no targets"
        for target in panel["targets"]:
            assert target["expr"].strip(), f"Empty PromQL in {panel['title']}"


def test_observability_shell_scripts_syntax():
    for script in ("check-rover-observability.sh", "install-observability.sh"):
        res = subprocess.run(
            ["bash", "-n", str(REPO_ROOT / "scripts" / script)],
            capture_output=True,
            text=True,
        )
        assert res.returncode == 0, f"{script} syntax error: {res.stderr}"
