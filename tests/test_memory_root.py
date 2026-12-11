"""Exercise the actual resolver CLI in disposable directories, never user memory."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

RESOLVER = (Path(__file__).resolve().parents[1]
            / "plugins/infrastructure/skills/memory-keeper/memory_root.py")


@pytest.fixture
def scope(tmp_path):
    root = tmp_path / "scope with spaces \u03a9"
    root.mkdir()
    env = {**os.environ, "CHIP_DESIGN_MEMORY_STRICT": "1",
           "CHIP_DESIGN_MEMORY_ROOT": str(root), "PYTHONUTF8": "1",
           "XDG_DATA_HOME": str(tmp_path / "global"),
           "LOCALAPPDATA": str(tmp_path / "global")}
    return root, env


def run(cwd, env, *args):
    return subprocess.run([sys.executable, str(RESOLVER), *args], cwd=cwd,
                          env=env, capture_output=True, encoding="utf-8", timeout=10)


def test_strict_root_is_inherited_from_any_cwd(tmp_path, scope):
    root, env = scope
    child = tmp_path / "child"
    child.mkdir()
    for cwd in (tmp_path, child):
        for args in ((), ("--memory-root", str(root))):
            result = run(cwd, env, *args)
            assert result.returncode == 0, result.stderr
            assert Path(result.stdout.strip()) == root
    assert list(root.iterdir()) == []  # no implicit seed or migration
    assert not (tmp_path / "global").exists()


@pytest.mark.parametrize("case", ["missing-env", "relative-env", "relative-explicit",
                                  "other-explicit", "missing-root", "file-root", "init"])
def test_strict_rejects_bad_configuration(tmp_path, scope, case):
    root, env = scope
    args = ()
    outside = tmp_path / "outside"
    if case == "missing-env":
        env.pop("CHIP_DESIGN_MEMORY_ROOT")
    elif case == "relative-env":
        env["CHIP_DESIGN_MEMORY_ROOT"] = root.name
    elif case == "relative-explicit":
        args = ("--memory-root", root.name)
    elif case == "other-explicit":
        args = ("--memory-root", str(outside))
    elif case == "missing-root":
        env["CHIP_DESIGN_MEMORY_ROOT"] = str(outside)
    elif case == "file-root":
        outside.write_text("sentinel", encoding="utf-8")
        env["CHIP_DESIGN_MEMORY_ROOT"] = str(outside)
    else:
        args = ("--init",)
    result = run(tmp_path, env, *args)
    assert result.returncode != 0, result.stdout
    assert not result.stdout.strip()
    assert not (tmp_path / "global").exists()
    if case == "file-root":
        assert outside.read_text(encoding="utf-8") == "sentinel"
    else:
        assert not outside.exists()
    assert list(root.iterdir()) == []


@pytest.mark.parametrize("kind", ["symlink", "hardlink", "junction"])
def test_strict_rejects_linked_state(tmp_path, scope, kind):
    root, env = scope
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "knowledge.md"
    sentinel.write_text("sentinel", encoding="utf-8")
    if kind == "junction":
        if os.name != "nt":
            pytest.skip("Windows junction control")
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J",
                        str(root / "rtl-design"), str(outside)], check=True,
                       capture_output=True, timeout=10)
    elif kind == "symlink":
        try:
            (root / "rtl-design").symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            pytest.skip(f"symlink unavailable: {exc}")
    else:
        os.link(sentinel, root / "knowledge.md")
    result = run(tmp_path, env)
    assert result.returncode != 0, result.stdout
    assert sentinel.read_text(encoding="utf-8") == "sentinel"
    assert not (tmp_path / "global").exists()


def test_non_strict_explicit_is_absolute_without_creation(tmp_path, scope):
    _, env = scope
    env.pop("CHIP_DESIGN_MEMORY_STRICT")
    result = run(tmp_path, env, "--memory-root", "missing")
    assert result.returncode == 0, result.stderr
    assert Path(result.stdout.strip()) == tmp_path / "missing"
    assert not (tmp_path / "missing").exists()


def test_non_strict_configured_root_never_falls_back(tmp_path, scope):
    _, env = scope
    env.pop("CHIP_DESIGN_MEMORY_STRICT")
    target = tmp_path / "file"
    target.write_text("sentinel", encoding="utf-8")
    env["CHIP_DESIGN_MEMORY_ROOT"] = str(target)
    result = run(tmp_path, env)
    assert result.returncode != 0, result.stdout
    assert not result.stdout.strip()
    assert target.read_text(encoding="utf-8") == "sentinel"
