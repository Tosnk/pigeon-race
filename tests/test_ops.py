"""Static checks of the run setup. The live checks are scripts/check.sh and scripts/persistence.sh."""
import os
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent


def compose():
    return (ROOT / "compose.yaml").read_text()


def test_ops1_three_services_with_health_gates():
    y = compose()
    for svc in ("db:", "app:", "simulator:"):
        assert re.search(rf"^  {svc}", y, re.M), svc
    assert y.count("condition: service_healthy") >= 2
    assert y.count("healthcheck:") >= 2


def test_ops2_free_multiarch_base_images_pinned_by_tag():
    y = compose()
    assert "image: postgres:16" in y
    df = (ROOT / "Dockerfile").read_text()
    assert re.search(r"^FROM python:3\.12-slim", df, re.M)
    reqs = (ROOT / "requirements.txt").read_text().split()
    assert reqs and all("==" in r for r in reqs)


def test_ops3_check_script_exists_and_uses_oracle():
    sh = (ROOT / "scripts" / "check.sh").read_text()
    py = (ROOT / "scripts" / "check.py").read_text()
    assert "check.py" in sh and "oracle" in py and "clock-audit" in py


def test_ops4_persistence_script_restarts_stack():
    sh = (ROOT / "scripts" / "persistence.sh").read_text()
    assert "docker compose down" in sh and "up -d" in sh


def test_ing6_named_volume_for_db():
    y = compose()
    assert re.search(r"pgdata:/var/lib/postgresql/data", y)
    assert re.search(r"^volumes:\s*\n\s+pgdata:", y, re.M)


def test_ops5_start_files_for_every_desktop():
    for name in ("start.sh", "start.command"):
        assert os.access(ROOT / name, os.X_OK), name
    assert "docker info" in (ROOT / "start.sh").read_text() and "docker info" in (ROOT / "start.bat").read_text()


def test_ops5_chosen_port_is_remembered():
    # otherwise a later plain `docker compose up` goes back to a busy 8000 and breaks the running app
    for name in ("start.sh", "start.bat"):
        assert "APP_PORT=" in (ROOT / name).read_text() and ".env" in (ROOT / name).read_text(), name
    assert ".env" in (ROOT / ".gitignore").read_text().split()


def test_ops6_verify_is_isolated_and_complete():
    sh = (ROOT / "scripts" / "verify.sh").read_text()
    assert "COMPOSE_PROJECT_NAME" in sh and "APP_PORT=0" in sh
    for step in ("pytest", "check.sh", "foreign_scenarios.py", "persistence.sh", "VERIFY OK"):
        assert step in sh, step
