import importlib.util
import pathlib
import subprocess
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
OBS_DIR = REPO_ROOT / "observability"


def _load_dashboard_builder():
    spec = importlib.util.spec_from_file_location("build_dashboard", OBS_DIR / "build-dashboard.py")
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_observability_yaml_files_parse():
    for name in (
        "prometheus.yml",
        "alerts.yml",
        "alertmanager.yml",
        "grafana-datasource.yml",
        "grafana-dashboards.yml",
    ):
        data = yaml.safe_load((OBS_DIR / name).read_text(encoding="utf-8"))
        assert isinstance(data, dict), f"{name} must parse to a YAML mapping"


def test_prometheus_federation_matches_rover_jobs():
    prom = yaml.safe_load((OBS_DIR / "prometheus.yml").read_text(encoding="utf-8"))
    jobs = {j["job_name"]: j for j in prom["scrape_configs"]}
    assert "rover-federation" in jobs
    fed = jobs["rover-federation"]
    assert fed["metrics_path"] == "/federate"
    assert fed["honor_labels"] is True
    assert '{job="rpi5-node-exporter"}' in fed["params"]["match[]"]
    assert '{job="rover-workloads"}' in fed["params"]["match[]"]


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
