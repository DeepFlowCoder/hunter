"""The job graph of the release and page workflows, read from the files GitHub Actions runs.

Intent source: the task «a release counts as published only when an installed copy can see it»: the Dec 16 re-run of a
failed page deploy died on «Multiple artifacts named github-pages» because build and deploy were one job, and the
release finished green while its page deploy failed.
"""
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"


def _jobs(name):
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))["jobs"]


def test_the_page_deploy_is_its_own_job_after_the_build_so_a_rerun_reuses_one_artifact():
    jobs = _jobs("pagina.yml")
    assert list(jobs) == ["construir", "desplegar"]
    assert jobs["desplegar"]["needs"] == "construir"
    assert jobs["desplegar"]["environment"]["name"] == "github-pages"
    assert "environment" not in jobs["construir"]
    uses = [step.get("uses", "") for step in jobs["construir"]["steps"]]
    assert any(u.startswith("actions/upload-pages-artifact") for u in uses)
    assert [step.get("uses", "").split("@")[0] for step in jobs["desplegar"]["steps"]] == ["actions/deploy-pages"]


def test_the_last_release_job_is_the_live_check_on_macos_after_the_release_is_published():
    jobs = _jobs("version.yml")
    last = list(jobs)[-1]
    assert last == "comprobar" and jobs[last]["needs"] == "publicar"
    assert jobs[last]["runs-on"].startswith("macos")
    assert jobs["publicar"]["needs"] == ["construir", "lista"]
