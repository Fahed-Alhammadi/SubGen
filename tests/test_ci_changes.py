"""CI skips the tests for a pull request of only texts. A mistake in that step would skip them for code, unseen."""

import os
import re
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ci.yaml"
GIT = ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false"]


def bash_has_mapfile():
    probe = ["bash", "-c", "help mapfile"]
    return bool(shutil.which("bash")) and subprocess.run(probe, check=False, capture_output=True).returncode == 0


pytestmark = pytest.mark.skipif(not (shutil.which("git") and bash_has_mapfile()), reason="needs git and bash 4 or newer")


def decide(repo, change):
    """Run the workflow's own step on a repository whose last commit is `change`."""
    (repo / ".github/workflows").mkdir(parents=True)
    shutil.copy(WORKFLOW, repo / ".github/workflows/ci.yaml")
    for name in ("README.md", "subgen/main.py", "docs/API.md"):
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(f"{name}\n")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    for message in ("main", "change"):
        if message == "change":
            change(repo)
        subprocess.run([*GIT, "add", "-A"], cwd=repo, check=True)
        subprocess.run([*GIT, "commit", "-qm", message], cwd=repo, check=True)
    step = re.search(r"- id: look\n +run: \|\n(.*?)\n\n", WORKFLOW.read_text(encoding="utf-8"), re.DOTALL)
    output = repo / "output"
    env = {**os.environ, "GITHUB_EVENT_NAME": "pull_request", "GITHUB_OUTPUT": str(output)}
    subprocess.run(["bash", "-eo", "pipefail", "-c", textwrap.dedent(step[1])], cwd=repo, env=env, check=True)
    return output.read_text().strip()


def write(*names):
    def change(repo):
        for name in names:
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text("changed\n")
    return change


@pytest.mark.parametrize("names", [["README.md"], ["docs/API.md", "Website/css/site.css", "screenshots/web/01.png"]])
def test_only_texts_run_no_tests(tmp_path, names):
    assert decide(tmp_path, write(*names)) == "code=false"


@pytest.mark.parametrize("names", [["subgen/main.py"], ["README.md", "subgen/main.py"], ["LICENSE"], ["subgen/notes.md"],
                                   ["new-folder/file"], [".github/workflows/ci.yaml.new"]])
def test_everything_else_runs_them(tmp_path, names):
    assert decide(tmp_path, write(*names)) == "code=true"


def test_code_moved_into_docs_runs_them(tmp_path):
    assert decide(tmp_path, lambda repo: (repo / "subgen/main.py").rename(repo / "docs/main.py")) == "code=true"
