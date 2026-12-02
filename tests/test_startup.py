import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class SessionStartTests(unittest.TestCase):
    def test_configured_launchers_report_the_workspace_doctor_result(self):
        repo = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(prefix="career ops hooks ") as directory:
            root = Path(directory)
            for name in ("career_ops", "examples", "scripts"):
                shutil.copytree(repo / name, root / name, ignore=shutil.ignore_patterns("__pycache__"))
            for name in (".agents/hooks.json", ".claude/settings.json", ".codex/hooks.json"):
                (root / name).parent.mkdir()
                shutil.copyfile(repo / name, root / name)
            for name in (".env.example", "requirements.txt"):
                shutil.copyfile(repo / name, root / name)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            cwd = root / "examples"
            env = {**os.environ, "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]}
            event = json.dumps({"cwd": str(cwd), "workspacePaths": [str(root)]})

            def launch(command, *, shell=False, workdir=cwd):
                child = subprocess.run(command, cwd=workdir, shell=shell, env=env, input=event,
                                       capture_output=True, text=True, check=True, timeout=120)
                return json.loads(child.stdout)

            def config(filename):
                return json.loads((root / filename).read_text(encoding="utf-8"))

            codex = config(".codex/hooks.json")["hooks"]["SessionStart"][0]["hooks"][0]
            output = launch(codex["commandWindows" if os.name == "nt" else "command"], shell=True)
            self.assertIn("needs attention (profile)", output["hookSpecificOutput"]["additionalContext"])
            self.assertTrue((root / "jobs/job.json").is_file())
            shutil.copyfile(root / "examples/profile.json", root / "resume/profile.json")

            claude = config(".claude/settings.json")["hooks"]["SessionStart"][0]["hooks"][0]
            args = [s.replace("${CLAUDE_PROJECT_DIR}", str(root)) for s in claude["args"]]
            launcher = shutil.which(claude["command"], path=env["PATH"])
            self.assertIsNotNone(launcher)
            output = launch([launcher, *args])
            self.assertIn("doctor passed", output["hookSpecificOutput"]["additionalContext"])

            agy = config(".agents/hooks.json")["career-ops-doctor"]["SessionStart"][0]
            output = launch(agy["command"], shell=True, workdir=root.parent)
            self.assertIn("doctor passed", output["injectSteps"][0]["systemMessage"]["systemMessage"])
            self.assertFalse((root / "runs").exists())
