"""GUI security helpers: token, Host/Origin, path containment."""

from __future__ import annotations

import ntpath
import os
import posixpath
from pathlib import Path

import pytest

from inveon.gui import security as sec


def test_token_is_random_and_compared_exactly() -> None:
    a, b = sec.new_token(), sec.new_token()
    assert a != b and len(a) >= 40
    assert sec.check_token(a, a)
    assert not sec.check_token(a, b)
    assert not sec.check_token(a, None)
    assert not sec.check_token(a, "")
    assert not sec.check_token(a, a[:-1])


def test_allowed_hosts_loopback() -> None:
    hosts = sec.allowed_hosts("127.0.0.1", 8123)
    assert {"127.0.0.1:8123", "localhost:8123", "[::1]:8123"} <= hosts
    assert sec.check_host("LOCALHOST:8123", hosts)
    assert not sec.check_host("localhost:8124", hosts)
    assert not sec.check_host("evil.example:8123", hosts)  # DNS rebinding
    assert not sec.check_host(None, hosts)
    assert not sec.check_host("127.0.0.1", hosts)  # port required


def test_allowed_hosts_non_loopback_is_strict() -> None:
    hosts = sec.allowed_hosts("192.168.1.5", 9000)
    assert hosts == frozenset({"192.168.1.5:9000"})
    assert not sec.is_loopback("192.168.1.5")
    assert sec.is_loopback("::1") and sec.is_loopback("localhost")


def test_origin_check() -> None:
    hosts = sec.allowed_hosts("127.0.0.1", 8000)
    assert sec.check_origin(None, hosts)
    assert sec.check_origin("http://127.0.0.1:8000", hosts)
    assert sec.check_origin("http://localhost:8000", hosts)
    assert not sec.check_origin("http://evil.example", hosts)
    assert not sec.check_origin("null", hosts)
    assert not sec.check_origin("https://127.0.0.1:8000", hosts)


def test_resolve_within_accepts_inside(tmp_path: Path) -> None:
    (tmp_path / "out").mkdir()
    f = tmp_path / "out" / "a.txt"
    f.write_text("x", encoding="utf-8")
    assert sec.resolve_within(tmp_path, "out/a.txt") == f.resolve()


@pytest.mark.parametrize(
    "rel", ["../secret.txt", "out/../../secret.txt", "/etc/passwd", "", "a\x00b", "\\x"]
)
def test_resolve_within_rejects_traversal_and_absolute(
    tmp_path: Path, rel: str
) -> None:
    root = tmp_path / "run"
    root.mkdir()
    (tmp_path / "secret.txt").write_text("s", encoding="utf-8")
    with pytest.raises(sec.PathRejectedError):
        sec.resolve_within(root, rel)


def test_resolve_within_rejects_directories_and_missing(tmp_path: Path) -> None:
    (tmp_path / "d").mkdir()
    with pytest.raises(sec.PathRejectedError):
        sec.resolve_within(tmp_path, "d")
    with pytest.raises(sec.PathRejectedError):
        sec.resolve_within(tmp_path, "nope.txt")


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_resolve_within_rejects_symlink_escape(tmp_path: Path) -> None:
    root = tmp_path / "run"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    (root / "link.txt").symlink_to(outside)
    (root / "dirlink").symlink_to(tmp_path)
    with pytest.raises(sec.PathRejectedError):
        sec.resolve_within(root, "link.txt")
    with pytest.raises(sec.PathRejectedError):
        sec.resolve_within(root, "dirlink/outside.txt")
    inside = root / "real.txt"
    inside.write_text("ok", encoding="utf-8")
    (root / "ok_link.txt").symlink_to(inside)
    assert sec.resolve_within(root, "ok_link.txt") == inside.resolve()


def test_is_within_windows_rules() -> None:
    nt = ntpath
    assert sec.is_within(r"C:\Runs\job\out\a.txt", r"c:\runs\JOB", nt)
    assert not sec.is_within(r"D:\Runs\job\a.txt", r"C:\Runs\job", nt)  # other drive
    assert not sec.is_within(r"C:\Runs\job2\a.txt", r"C:\Runs\job", nt)  # prefix only
    assert sec.is_within(r"C:\Runs\job", r"C:\Runs\job", nt)


def test_is_within_posix_rules() -> None:
    px = posixpath
    assert sec.is_within("/a/b/c", "/a/b", px)
    assert not sec.is_within("/a/bc", "/a/b", px)
    assert not sec.is_within("/A/b/c", "/a/b", px)  # case-sensitive


def test_user_config_path(tmp_path: Path) -> None:
    y = tmp_path / "c.yaml"
    y.write_text("name: x\n", encoding="utf-8")
    assert sec.validate_user_config_path(str(y)) == y.resolve()
    t = tmp_path / "c.txt"
    t.write_text("x", encoding="utf-8")
    for bad in (str(t), str(tmp_path / "missing.yml"), "", str(tmp_path)):
        with pytest.raises(sec.PathRejectedError):
            sec.validate_user_config_path(bad)
