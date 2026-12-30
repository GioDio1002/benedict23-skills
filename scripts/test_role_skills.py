import datetime
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1] / "src/skills"


def run(tmp, script, *args, ok=True, offline=False):
    folder = "role-ability-evaluation" if script == "local_work" else "role-usage-review"
    env = dict(os.environ, HOME=str(tmp), CLAUDE_CONFIG_DIR=str(tmp), CODEX_HOME=str(tmp),
               DSH_HOME=str(tmp), XDG_DATA_HOME=str(tmp), GIT_CONFIG_NOSYSTEM="1")
    if offline:
        env["PATH"] = ""
    result = subprocess.run([sys.executable, ROOT / folder / "scripts" / (script + ".py"), *args],
                            cwd=tmp, env=env, capture_output=True, text=True, timeout=30)
    assert (result.returncode == 0) == ok, result.stderr
    log = json.loads(next(line for line in result.stderr.splitlines() if line.startswith('{"timestamp"')))
    assert (log["status_code"] == 200) == ok and log["duration_ms"] >= 0
    return result.stdout


def test_usage(tmp_path):
    tmp = tmp_path.resolve()
    (tmp / "projects").mkdir()
    prompt = dict(type="user", uuid="q", sessionId="private-id", message=dict(content="private-text"), timestamp=datetime.datetime.now().astimezone().isoformat())
    rows = [prompt, dict(type="custom-title", sessionId="private-id", customTitle="private-title"),
            dict(type="assistant", sessionId="private-id", timestamp=datetime.datetime.now().astimezone().isoformat(),
                 message=dict(model="test", id="1", usage=dict(input_tokens=50, output_tokens=10)))]
    (tmp / "projects/log.jsonl").write_text("\n".join(map(json.dumps, rows)))
    (tmp / "projects/link.jsonl").symlink_to(tmp / "projects/log.jsonl")
    run(tmp, "usage", "--tool", "claude", "--json", "stats")
    assert "private-" not in (tmp / "stats").read_text()
    assert (tmp / "stats").stat().st_mode & 0o077 == 0
    (tmp / "tasks").write_text("date,title\n" + str(datetime.date.today()) + ",private-task\n")
    run(tmp, "workload", "--csv", "tasks", "--json", "work")
    assert "private-" not in (tmp / "work").read_text()
    run(tmp, "tokens", "stats", "--role", "software", "--work", "work", "--out", "cost")
    run(tmp, "render", "cost.html", "summary.pdf", "--title", "Summary", offline=True)


def test_work(tmp_path):
    project = tmp_path / "private-name"
    project.mkdir()
    (project / "sample.py").write_text("pass")
    assert "private-name" not in run(tmp_path, "local_work", "--repo", project)
    run(tmp_path, "local_work", "--repo", str(project)+"@--help", ok=False)


def test_chart(tmp_path):
    run(tmp_path, "evaluate", "--role", "software", "--level", "senior", "--out", "rank",
        "--score", "craft=80:measured", "--score", "delivery=70:shown", "--score", "thinking=75:shown")
    run(tmp_path, "render", "rank.html", "report.pdf", "--title", "Review", offline=True)
    assert "<svg" in (tmp_path / "report.html").read_text()
    (tmp_path / "link.html").symlink_to(tmp_path / "absent")
    run(tmp_path, "render", "rank.html", "link.pdf", "--title", "Test", offline=True, ok=False)
    assert not (tmp_path / "absent").exists()


@pytest.mark.parametrize("body", ['<script/>', '<img src="file:///test"/>', '<p onclick="test"/>',
                                  '<svg><rect fill="url(https://example.org)"/></svg>'])
def test_reject(tmp_path, body):
    (tmp_path / "body").write_text(body)
    run(tmp_path, "render", "body", "out.pdf", "--title", "Summary", offline=True, ok=False)
    assert not (tmp_path / "out.html").exists()


def test_git(tmp_path):
    project = tmp_path / "private-repo"
    project.mkdir()
    for args in (["init", "-b", "main"], ["config", "user.name", "Example"],
                 ["config", "user.email", "test@example.org"], ["add", "."],
                 ["commit", "-m", "private-message"]):
        (project / "sample.py").write_text("pass\n")
        subprocess.run(["git", *args], cwd=project, check=True, env={"HOME": str(tmp_path), "PATH": os.environ["PATH"]})
    report = run(tmp_path, "local_work", "--repo", project)
    assert json.loads(report)["changes"] == 1
    assert "private-" not in report
