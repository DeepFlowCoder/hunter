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


def _scripts(job):
    return [step.get("run", "") for step in job["steps"]]


def test_the_page_deploy_is_its_own_job_after_the_build_so_a_rerun_reuses_one_artifact():
    jobs = _jobs("pagina.yml")
    assert list(jobs) == ["construir", "desplegar"]
    assert jobs["desplegar"]["needs"] == "construir"
    assert jobs["desplegar"]["environment"]["name"] == "github-pages"
    assert "environment" not in jobs["construir"]
    uses = [step.get("uses", "") for step in jobs["construir"]["steps"]]
    assert any(u.startswith("actions/upload-pages-artifact") for u in uses)
    assert [step.get("uses", "").split("@")[0] for step in jobs["desplegar"]["steps"]] == ["actions/deploy-pages"]


def test_the_release_publishes_then_deploys_the_page_on_main_and_waits_then_probes_the_live_lists():
    jobs = _jobs("version.yml")
    assert list(jobs)[-2:] == ["pagina", "comprobar"]
    assert jobs["publicar"]["needs"] == ["construir", "lista"]
    # own job after publicar: re-running the failed jobs of an existing release re-dispatches the page and probes
    assert jobs["pagina"]["needs"] == "publicar" and jobs["comprobar"]["needs"] == "pagina"
    assert jobs["comprobar"]["runs-on"].startswith("macos")
    script = "\n".join(_scripts(jobs["pagina"]))
    assert "gh workflow run pagina.yml" in script and "--ref main" in script  # the environment only accepts main
    assert "gh run watch \"$ID\"" in script and "--exit-status" in script  # waits for that run by id and fails with it
    assert "gh workflow run" not in "\n".join(_scripts(jobs["publicar"]))


def test_the_signed_lists_are_built_on_the_previous_releases_lists_so_each_keeps_the_other_channels_item():
    """Bug guarded: the step that downloads the previous lists was dropped, so every list kept only its own version."""
    scripts = _scripts(_jobs("version.yml")["lista"])
    fetch = next(i for i, s in enumerate(scripts) if "gh release download" in s and "--dir previa" in s)
    sign = next(i for i, s in enumerate(scripts) if "tooling/lista_versiones.py" in s)
    assert fetch < sign and "--previa" in scripts[sign]
