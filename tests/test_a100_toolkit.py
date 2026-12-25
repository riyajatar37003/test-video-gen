import os
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parent.parent


def test_toolkit_submission_only_stages_worker_code(tmp_path):
    tool = tmp_path / "fake-toolkit"
    tool.write_text('#!/bin/sh\nfind "$3" -type f -print | sed "s#$3/##" | sort\n')
    tool.chmod(0o755)
    result = subprocess.run(
        ["bash", str(ROOT / "scripts" / "start-a100.sh")],
        cwd=ROOT, text=True, capture_output=True, check=True,
        env={**os.environ, "EAI_GPU_SCRIPT": str(tool), "EAI_DRY_RUN": "1"},
    )
    assert result.stdout.splitlines() == [
        "a100_worker/__init__.py", "a100_worker/app.py",
        "a100_worker/inference.py", "a100_worker/requirements.txt",
    ]
