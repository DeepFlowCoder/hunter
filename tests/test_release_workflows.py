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
    sign = next(i for i, s in enumerate(scripts) if "-m tooling.lista_versiones" in s)
    assert fetch < sign and "--previa" in scripts[sign]


def test_the_lists_are_signed_only_after_the_real_sparkle_tests_pass_in_a_job_without_the_key():
    """Intent source: the request that no unpinned package runs beside the update key, with the Sparkle channel tests
    still run before the lists are signed (the release skill, Releases). Bug guarded: the signing job no longer waits
    for them."""
    jobs = _jobs("version.yml")
    needs = jobs["lista"]["needs"]
    assert "sparkle" in ([needs] if isinstance(needs, str) else needs)
    assert any("tests/test_canal_sparkle.py" in s for s in _scripts(jobs["sparkle"]))
    assert "secrets." not in str(jobs["sparkle"])


ASC_SECRETS = ("HUNTER_ASC_KEY", "HUNTER_ASC_KEY_ID", "HUNTER_ASC_ISSUER_ID", "HUNTER_ASC_TEAM_ID")


def _workflow(name):
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def test_the_iphone_upload_rides_the_release_after_it_is_published_and_skips_test_versions():
    """Intent source: the task «GitHub firma la app y sube cada versión a TestFlight»: a job of version.yml on
    xcode-27, nothing uploads without the version approval (the tag), the key in a tag-only environment.
    Bug guarded: the job starting before the release exists, or on a test version whose number is not numeric."""
    job = _jobs("version.yml")["testflight"]
    assert job["runs-on"] == "xcode-27"
    assert job["needs"] == "publicar"
    assert job["environment"] == "testflight"
    assert "-prueba." in job["if"]
    assert any("tooling/testflight_upload.sh" in s for s in _scripts(job))


def test_the_app_store_connect_key_is_read_only_by_jobs_of_the_tag_only_environment():
    """Intent source: «pull requests never see it»: every job that names an Apple secret declares the testflight
    environment (which the repository restricts to v* tags), and no pull request workflow names one."""
    for path in sorted(WORKFLOWS.glob("*.yml")):
        workflow = _workflow(path.name)
        for name, job in workflow["jobs"].items():
            if any(f"secrets.{n}" in str(job) for n in ASC_SECRETS):
                assert job.get("environment") == "testflight", f"{path.name} {name}"
                assert "pull_request" not in (workflow.get("on") or workflow.get(True) or {}), path.name


def test_the_rebuild_runs_on_a_version_tag_started_daily_from_main_without_any_secret():
    """Intent source: «a scheduled workflow rebuilds the latest released tag, unchanged except its build number, once
    the newest build is 75 days old». The environment refuses main, so the schedule only dispatches on the tag."""
    renew = _workflow("testflight-renew.yml")
    triggers = renew.get("on") or renew.get(True)
    assert "schedule" in triggers
    assert "secrets." not in str(renew["jobs"])
    assert any("gh workflow run testflight-rebuild.yml" in s and '--ref "$TAG"' in s
               for job in renew["jobs"].values() for s in _scripts(job))
    rebuild = _workflow("testflight-rebuild.yml")
    assert list(rebuild.get("on") or rebuild.get(True)) == ["workflow_dispatch"]
    script = "\n".join(_scripts(rebuild["jobs"]["rebuild"]))
    assert "refs/tags/v*" in script and "testflight_upload.sh" in script and script.rstrip().endswith("renew")


def test_the_key_check_is_hand_run_and_prints_no_secret():
    """Intent source: «a hand-run check like llave.yml confirms the key works and prints only whether it does»."""
    check = _workflow("testflight-key-check.yml")
    assert list(check.get("on") or check.get(True)) == ["workflow_dispatch"]
    job = check["jobs"]["check"]
    assert job["environment"] == "testflight"
    assert "set -x" not in "\n".join(_scripts(job))


def test_the_release_upload_and_the_rebuild_share_one_concurrency_group_per_tag():
    """Bug guarded: the daily rebuild started while the release was still archiving, both picked the same build
    number and Apple refused one upload."""
    release = _jobs("version.yml")["testflight"]["concurrency"]
    rebuild = _workflow("testflight-rebuild.yml")["jobs"]["rebuild"]["concurrency"]
    assert release == rebuild == {"group": "testflight-${{ github.ref_name }}"}


def test_the_release_build_its_icon_check_and_the_simulator_journey_run_on_xcode_27():
    """Intent source: the task «GitHub compila la app de iPhone con el SDK de iOS 27» (App Store Connect requires the iOS 27
    SDK from April 2027), and the task that moves the simulator journey to xcode-27 once it passes on iOS 27. Bug
    guarded: the Release build, the icon check or the journey moving back to a macos-26 runner, or the journey job
    rebuilding the Release app."""
    jobs = _jobs("ios.yml")
    assert jobs["ios-release"]["runs-on"] == "xcode-27"
    assert jobs["ios"]["runs-on"] == "xcode-27"
    assert "dd-release" not in str(jobs["ios"])
