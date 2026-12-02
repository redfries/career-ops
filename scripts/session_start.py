"""Translate the local startup command's result for a SessionStart hook."""

import json
import os
from pathlib import Path
import subprocess
import sys


def startup_message(root):
    python = root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    try:
        result = subprocess.run(
            [str(python) if python.is_file() else sys.executable, "-m", "career_ops"],
            cwd=root, capture_output=True, timeout=100,
        )
        report = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return "Career Ops startup failed. Run python -m career_ops in the project to diagnose it."
    if result.returncode == 0 and report.get("ready") is True:
        return "Career Ops doctor passed for baseline setup. Preparation checks the chosen posting."
    failed = [name for name, check in report.get("checks", {}).items() if check["state"] == "failed"]
    if failed:
        return ("Career Ops doctor needs attention (" + ", ".join(failed) + "). "
                "Run doctor with the project interpreter for the affected fields and fixes.")
    return "Career Ops startup failed. Run python -m career_ops in the project to diagnose it."


if __name__ == "__main__":
    message = startup_message(Path(__file__).resolve().parents[1])
    if sys.argv[1:] == ["antigravity"]:
        output = {"injectSteps": [{"systemMessage": {"systemMessage": message}}]}
    else:
        output = {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": message}}
    print(json.dumps(output))
