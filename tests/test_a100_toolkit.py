import os
from pathlib import Path
import subprocess

from packaging.specifiers import SpecifierSet
from packaging.version import Version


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


def test_default_image_uses_verified_element_ai_cuda_runtime(tmp_path):
    tool = tmp_path / "fake-toolkit"
    tool.write_text('#!/bin/sh\nprintf "%s\\n" "$EAI_IMAGE"\n')
    tool.chmod(0o755)
    result = subprocess.run(
        ["bash", str(ROOT / "scripts" / "start-a100.sh")],
        cwd=ROOT, text=True, capture_output=True, check=True,
        env={key: value for key, value in os.environ.items() if key != "EAI_IMAGE"}
        | {"EAI_GPU_SCRIPT": str(tool), "EAI_DRY_RUN": "1"},
    )
    assert result.stdout.strip() == "vllm/vllm-openai:latest"


def test_requirements_preserve_verified_torch_version():
    requirements = (ROOT / "a100_worker" / "requirements.txt").read_text().splitlines()
    torch_requirement = next(line.removeprefix("torch") for line in requirements if line.startswith("torch"))
    assert Version("2.14.0") in SpecifierSet(torch_requirement)


def test_staged_code_directory_is_traversable_by_remote_worker(tmp_path):
    tool = tmp_path / "fake-toolkit"
    tool.write_text(
        '#!/bin/sh\npython3 -c "import os, sys; '
        'print(oct(os.stat(sys.argv[1]).st_mode & 0o777))" "$3"\n'
    )
    tool.chmod(0o755)
    result = subprocess.run(
        ["bash", str(ROOT / "scripts" / "start-a100.sh")],
        cwd=ROOT, text=True, capture_output=True, check=True,
        env={**os.environ, "EAI_GPU_SCRIPT": str(tool), "EAI_DRY_RUN": "1"},
    )
    assert result.stdout.strip() == "0o755"


def test_launcher_uses_fresh_code_namespace_after_private_bundle_upload(tmp_path):
    tool = tmp_path / "fake-toolkit"
    tool.write_text('#!/bin/sh\nprintf "%s\\n" "$2"\n')
    tool.chmod(0o755)
    result = subprocess.run(
        ["bash", str(ROOT / "scripts" / "start-a100.sh")],
        cwd=ROOT, text=True, capture_output=True, check=True,
        env={**os.environ, "EAI_GPU_SCRIPT": str(tool), "EAI_DRY_RUN": "1"},
    )
    assert result.stdout.strip() == "frameforge_a100_cuda"


def test_launcher_uses_python3_available_in_vllm_image(tmp_path):
    tool = tmp_path / "fake-toolkit"
    tool.write_text('#!/bin/sh\nprintf "%s\\n" "$7"\n')
    tool.chmod(0o755)
    result = subprocess.run(
        ["bash", str(ROOT / "scripts" / "start-a100.sh")],
        cwd=ROOT, text=True, capture_output=True, check=True,
        env={**os.environ, "EAI_GPU_SCRIPT": str(tool), "EAI_DRY_RUN": "1"},
    )
    assert "python3 --version" in result.stdout
    assert "python3 -m pip install" in result.stdout
    assert "exec python3 -m uvicorn" in result.stdout


def test_launcher_sets_persistent_hf_cache_before_importing_worker(tmp_path):
    tool = tmp_path / "fake-toolkit"
    tool.write_text('#!/bin/sh\nprintf "%s\\n" "$7"\n')
    tool.chmod(0o755)
    result = subprocess.run(
        ["bash", str(ROOT / "scripts" / "start-a100.sh")],
        cwd=ROOT, text=True, capture_output=True, check=True,
        env={**os.environ, "EAI_GPU_SCRIPT": str(tool), "EAI_DRY_RUN": "1"},
    )
    assert 'export HF_HOME=' in result.stdout
    assert '.hf_cache' in result.stdout
    assert result.stdout.index("export HF_HOME=") < result.stdout.index("python3 -m uvicorn")


def test_worker_requirements_install_pinned_diffusers_without_git_binary():
    requirements = (ROOT / "a100_worker" / "requirements.txt").read_text()
    assert "git+https://" not in requirements
    assert "diffusers @ https://github.com/huggingface/diffusers/archive/0fe91f0368fa636e43701120873fd4270a2e0915.tar.gz" in requirements
