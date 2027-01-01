"""The two workflows for a project with npm, their steps run in bash.

npm is a stand-in that records its calls and fails the scripts a test names.
The audit reads the files the action node/freshness-audit really writes, made
here by its npm_audit.py from an answer of npm.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
FIXTURE = ROOT / "tests" / "fixtures" / "node-project"
DOCUMENT = (ROOT / "docs" / "CI.md").read_text("utf-8")


def _workflow(name: str) -> dict[Any, Any]:
    return yaml.safe_load((WORKFLOWS / name).read_text("utf-8"))


CHECKS = _workflow("node-checks.yml")
AUDIT = _workflow("node-dependency-audit.yml")
CI = _workflow("ci.yml")["jobs"]


def _inputs(workflow: dict[Any, Any]) -> dict[str, dict[str, Any]]:
    # YAML 1.1 reads the key ``on`` as True.
    return workflow[True]["workflow_call"]["inputs"]


def _steps(workflow: dict[Any, Any]) -> list[dict[str, Any]]:
    (job,) = workflow["jobs"].values()
    return job["steps"]


def _step(workflow: dict[Any, Any], name: str) -> dict[str, Any]:
    (step,) = [s for s in _steps(workflow) if s.get("name") == name]
    return step


in_bash = pytest.mark.skipif(sys.platform == "win32", reason="the step runs in bash")
with_jq = pytest.mark.skipif(shutil.which("jq") is None, reason="the step needs jq")


# --- node-checks.yml ----------------------------------------------------------

FAKE_NPM = """#!/bin/bash
echo "$*" >> "$NPM_LOG"
case " $FAILING " in *" $2 "*) exit 1 ;; esac
"""


def _run_scripts(
    tmp_path: Path, scripts: str, failing: str = ""
) -> tuple[int, str, list[str]]:
    """Exit code, output and the calls of npm."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    npm = bin_dir / "npm"
    npm.write_text(FAKE_NPM)
    npm.chmod(0o755)
    (tmp_path / "a-file").touch()
    log = tmp_path / "npm.log"
    log.touch()
    script = tmp_path / "step.sh"
    script.write_text(_step(CHECKS, "Run the scripts")["run"])
    done = subprocess.run(
        # GitHub runs a step without a shell of its own with bash -e.
        ["bash", "-e", str(script)],
        cwd=tmp_path,
        env={
            "PATH": f"{bin_dir}:/usr/bin:/bin",
            "NPM_LOG": str(log),
            "SCRIPTS": scripts,
            "FAILING": failing,
        },
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, done.stdout + done.stderr, log.read_text().splitlines()


@in_bash
def test_every_named_script_runs_in_order(tmp_path):
    code, out, calls = _run_scripts(tmp_path, "lint types:check\n  test build\n")
    assert code == 0, out
    assert calls == ["run lint", "run types:check", "run test", "run build"]
    assert "::error::" not in out


@in_bash
def test_a_failed_script_fails_the_job_after_the_others_ran(tmp_path):
    code, out, calls = _run_scripts(tmp_path, "lint test build", failing="lint test")
    assert code == 1
    assert calls == ["run lint", "run test", "run build"]
    assert "::error::Failed: lint test\n" in out


@in_bash
def test_the_last_script_alone_fails_the_job(tmp_path):
    code, out, _ = _run_scripts(tmp_path, "lint build", failing="build")
    assert code == 1
    assert "::error::Failed: build\n" in out


@in_bash
@pytest.mark.parametrize("scripts", ["", "  \n"])
def test_no_script_is_no_pass(tmp_path, scripts):
    code, out, calls = _run_scripts(tmp_path, scripts)
    assert code == 1 and calls == []
    assert "::error::No script is named" in out


@in_bash
def test_a_script_name_is_no_pattern_for_files(tmp_path):
    _, _, calls = _run_scripts(tmp_path, "a-*")
    assert calls == ["run a-*"]


def test_the_project_is_installed_from_its_lockfile():
    folder = "${{ inputs.directory }}"
    install = _step(CHECKS, "Install dependencies (locked)")
    assert install["run"] == "npm ci --no-audit --no-fund"
    assert install["working-directory"] == folder
    assert _step(CHECKS, "Run the scripts")["working-directory"] == folder
    node = _step(CHECKS, "Install Node")["with"]
    assert node == {
        "node-version": "${{ matrix.node-version }}",
        "cache": "npm",
        "cache-dependency-path": f"{folder}/package-lock.json",
    }


# --- node-dependency-audit.yml ------------------------------------------------

ADVISORY = "GHSA-aaaa-bbbb-cccc"
ANSWER = {
    "vulnerabilities": {
        "bad": {
            "name": "bad",
            "via": [{"url": f"https://github.com/advisories/{ADVISORY}"}],
            "nodes": ["node_modules/bad"],
            "fixAvailable": {"name": "bad", "version": "1.1.0"},
        }
    }
}
LOCKFILE = {
    "lockfileVersion": 3,
    "packages": {"": {}, "node_modules/bad": {"version": "1.0.0"}},
}


def _gate(
    tmp_path: Path, answer: dict[str, Any] | None, ignore: str = ""
) -> tuple[int, str]:
    """The exit code and the output of the gate after npm gave ``answer``. None
    leaves no findings at all."""
    findings = tmp_path / "findings"
    if answer is not None:
        folder = tmp_path / "web"
        folder.mkdir()
        (folder / "package-lock.json").write_text(json.dumps(LOCKFILE), "utf-8")
        (tmp_path / "audit.json").write_text(json.dumps(answer), "utf-8")
        action = ROOT / "actions" / "node" / "freshness-audit" / "npm_audit.py"
        subprocess.run(
            [sys.executable, str(action)],
            env=os.environ
            | {
                "ROOT": str(tmp_path),
                "LOCKFILE": "web/package-lock.json",
                "AUDIT": str(tmp_path / "audit.json"),
                "IGNORE_VULNS": ignore,
                "FINDINGS": str(findings),
            },
            capture_output=True,
            check=True,
        )
    script = tmp_path / "gate.sh"
    script.write_text(_step(AUDIT, "No known vulnerability")["run"])
    done = subprocess.run(
        ["bash", "-e", str(script)],
        env={"PATH": os.environ["PATH"], "FINDINGS": str(findings)},
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, done.stdout


@in_bash
@with_jq
def test_a_known_vulnerability_fails_the_audit(tmp_path):
    code, out = _gate(tmp_path, ANSWER)
    assert code == 1
    assert out == (
        "::error file=web/package-lock.json::bad 1.0.0 has the known "
        f"vulnerability {ADVISORY}, fixed in 1.1.0\n"
    )


@in_bash
@with_jq
def test_a_vulnerability_without_a_fix_is_named_without_one(tmp_path):
    answer = json.loads(json.dumps(ANSWER))
    answer["vulnerabilities"]["bad"]["fixAvailable"] = False
    code, out = _gate(tmp_path, answer)
    assert code == 1
    assert out.endswith(f"vulnerability {ADVISORY}\n")


@in_bash
@with_jq
@pytest.mark.parametrize(
    ("answer", "ignore"), [({"vulnerabilities": {}}, ""), (ANSWER, ADVISORY)]
)
def test_a_clean_or_waived_lockfile_passes(tmp_path, answer, ignore):
    code, out = _gate(tmp_path, answer, ignore)
    assert code == 0
    assert out == "1 pinned versions, no known vulnerability.\n"


@in_bash
@with_jq
def test_an_audit_without_an_answer_is_no_pass(tmp_path):
    code, out = _gate(tmp_path, {"message": "down", "statusCode": 503})
    assert code == 1
    assert out.startswith("::error::The npm audit endpoint gave no result.")
    assert "It answered 503." in out and "Nothing was audited" in out


@in_bash
@with_jq
def test_missing_findings_are_no_pass(tmp_path):
    code, out = _gate(tmp_path, None)
    assert code == 1
    assert out.startswith("::error::The audit left no result. Nothing was audited")


def test_the_audit_asks_through_the_action_of_the_freshness_report():
    ask = _step(AUDIT, "Ask npm what is known against the lockfile")
    assert ask["uses"] == "benethos-hub/.github/actions/node/freshness-audit@main"
    assert ask["with"] == {
        "findings": _step(AUDIT, "No known vulnerability")["env"]["FINDINGS"],
        "directory": "${{ inputs.directory }}",
        "ignore-vulns": "${{ inputs.ignore-vulns }}",
    }


# --- both ---------------------------------------------------------------------

both = pytest.mark.parametrize("workflow", [CHECKS, AUDIT], ids=["checks", "audit"])


@both
def test_read_access_is_enough_and_no_secret_is_asked_for(workflow):
    (job,) = workflow["jobs"].values()
    assert workflow["permissions"] == {"contents": "read"}
    assert "permissions" not in job
    assert set(workflow[True]["workflow_call"]) == {"inputs"}
    assert "secrets." not in json.dumps(workflow["jobs"])
    checkout = _steps(workflow)[0]
    assert checkout["uses"].startswith("actions/checkout@")
    assert checkout["with"] == {"persist-credentials": False}


@both
def test_no_input_is_written_into_a_script(workflow):
    assert not [s for s in _steps(workflow) if "${{" in s.get("run", "")]


@both
def test_every_input_has_a_default_and_a_line_in_the_document(workflow):
    section = DOCUMENT.split("\n## A project with npm\n")[1].split("\n## ")[0]
    for name, declared in _inputs(workflow).items():
        assert "default" in declared, name
        assert f"\n| `{name}` |" in section, f"docs/CI.md names no {name}"


def test_ci_tries_both_on_the_project_in_fixtures():
    folder = FIXTURE.relative_to(ROOT).as_posix()
    checks, audit = CI["node-checks"], CI["node-audit"]
    assert checks["uses"] == "./.github/workflows/node-checks.yml"
    assert audit["uses"] == "./.github/workflows/node-dependency-audit.yml"
    assert checks["with"]["directory"] == audit["with"]["directory"] == folder
    package = json.loads((FIXTURE / "package.json").read_text("utf-8"))
    assert checks["with"]["scripts"].split() == list(package["scripts"])
