"""Cycle 1 Pytest Suite: Stable vs Alpha Auto-Updater, Settings Bug Fix & Build Metadata.

Strictly isolated in temporary SPOOLPILOT_DATA_DIR — never touches production DB or real GitHub.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "spoolpilot_alpha_updater_test"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))

    import backend.db as db_mod
    import backend.main as main_mod
    from backend import updater

    monkeypatch.setattr(db_mod, "DATA_DIR", data_dir)
    monkeypatch.setattr(db_mod, "DB_PATH", data_dir / "bambuspool.db")
    monkeypatch.setattr(db_mod, "THUMBNAILS_DIR", data_dir / "thumbnails")
    monkeypatch.setattr(db_mod, "PHOTOS_DIR", data_dir / "photos")
    monkeypatch.setattr(db_mod, "ARCHIVES_DIR", data_dir / "archives")
    monkeypatch.setattr(db_mod, "DOWNLOADS_DIR", data_dir / "downloads")
    monkeypatch.setattr(db_mod, "LIBRARY_DIR", data_dir / "library")
    monkeypatch.setattr(db_mod, "TEMP_DIR", data_dir / "temp")
    monkeypatch.setattr(db_mod, "LOGS_DIR", data_dir / "logs")
    monkeypatch.setattr(db_mod, "BACKUPS_INTERNAL_DIR", data_dir / "backups")

    updater.clear_release_cache()
    asyncio.run(db_mod.init_db())
    return data_dir, db_mod, main_mod, updater


def _make_mock_client(routes: dict[str, tuple[int, Any]], calls_log: list[str] | None = None) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if calls_log is not None:
            calls_log.append(url)
        if url in routes:
            code, body = routes[url]
            return httpx.Response(
                code,
                content=json.dumps(body).encode("utf-8"),
                headers={"content-type": "application/json"},
            )
        return httpx.Response(404, json={"message": "Not Found"})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_patch_settings_persists_auto_check_updates_and_update_channel_and_normalizes_invalid(isolated_env):
    """Live v8.2.0 bug fix: PATCH /api/settings persists auto_check_updates and update_channel (normalizing invalid values)."""
    _, db_mod, main_mod, _ = isolated_env

    with TestClient(main_mod.app) as client:
        # Default settings should include update_channel="stable" and auto_check_updates="true"
        r_init = client.get("/api/updater/status")
        assert r_init.status_code == 200
        assert r_init.json()["update_channel"] == "stable"

        # Patch auto_check_updates=false and update_channel="alpha"
        r1 = client.patch("/api/settings", json={"auto_check_updates": False, "update_channel": "alpha"})
        assert r1.status_code == 200

        async def _read_settings():
            conn = await db_mod.get_db()
            try:
                return await db_mod.get_all_settings(conn)
            finally:
                await conn.close()

        st1 = asyncio.run(_read_settings())
        assert st1["auto_check_updates"] == "false"
        assert st1["update_channel"] == "alpha"

        # Mobile bundle must expose update_channel="alpha" and auto_check_updates=False
        r_bundle = client.get("/api/mobile/bundle")
        assert r_bundle.status_code == 200
        b_settings = r_bundle.json()["settings"]
        assert b_settings["update_channel"] == "alpha"
        assert b_settings["auto_check_updates"] is False

        # Invalid update_channel is strictly rejected with 422 (H3-15 validation); valid "stable" succeeds
        r_bad = client.patch("/api/settings", json={"update_channel": "nightly-bogus"})
        assert r_bad.status_code == 422
        r2 = client.patch("/api/settings", json={"auto_check_updates": True, "update_channel": "stable"})
        assert r2.status_code == 200
        st2 = asyncio.run(_read_settings())
        assert st2["auto_check_updates"] == "true"
        assert st2["update_channel"] == "stable"






def test_get_installed_build_info_reads_build_info_json(isolated_env, tmp_path: Path):
    """get_installed_build_info reads build_info.json when present and falls back cleanly when absent."""
    _, _, _, updater = isolated_env

    # Missing build_info.json -> stable fallback
    empty_dir = tmp_path / "no_build_info"
    empty_dir.mkdir()
    info_default = updater.get_installed_build_info("8.2.0", base_dir=empty_dir)
    assert info_default["channel"] == "stable"
    assert info_default["commit_sha"] == ""

    # Present alpha build_info.json
    alpha_dir = tmp_path / "with_build_info"
    alpha_dir.mkdir()
    (alpha_dir / "build_info.json").write_text(
        json.dumps({"version": "8.2.0", "channel": "alpha", "commit_sha": "a1b2c3d", "built_at": "2026-11-28T18:30:00Z"}),
        encoding="utf-8",
    )
    info_alpha = updater.get_installed_build_info("8.2.0", base_dir=alpha_dir)
    assert info_alpha["channel"] == "alpha"
    assert info_alpha["commit_sha"] == "a1b2c3d"
    assert info_alpha["built_at"] == "2026-11-28T18:30:00Z"


def test_portable_test_build_cannot_install_another_channel(isolated_env, tmp_path, monkeypatch):
    from backend import updater, main
    from backend.routers import settings

    (tmp_path / "build_info.json").write_text(json.dumps({"channel": "test", "commit_sha": "abcdef1"}))
    info = updater.get_installed_build_info(main.app.version, base_dir=tmp_path)
    assert info["channel"] == "test"
    monkeypatch.setattr(settings, "get_installed_build_info", lambda _: info)
    with TestClient(main.app) as client:
        assert client.get("/api/updater/status").json()["update_channel"] == "test"
        for channel in ("alpha", "stable"):
            result = client.get("/api/updater/check", params={"channel": channel, "force": True}).json()
            assert result["manual_update"] and not result["update_available"]
            assert client.post("/api/updater/install-windows", json={"channel": channel}).status_code == 409


def test_p0_url_allowlist_blocks_dot_segments_encoded_traversal_and_redirect_hops(isolated_env, tmp_path: Path):
    """P0 regression: dot-segment, encoded traversal, port/userinfo, and unsafe redirect hops are blocked."""
    _, _, _, updater = isolated_env

    blocked_urls = [
        "https://github.com/jakubwichnera87-byte/SpoolPilot/../../attacker/evil-repo/releases/download/v1/SpoolPilot_Setup_alpha.exe",
        "https://github.com/jakubwichnera87-byte/SpoolPilot/..%2F..%2Fattacker/evil-repo/releases/download/v1/SpoolPilot_Setup_alpha.exe",
        "https://github.com/jakubwichnera87-byte/SpoolPilot/%2e%2e/%2e%2e/attacker/evil.exe",
        "https://github.com/jakubwichnera87-byte/SpoolPilot/%252e%252e/%252e%252e/attacker/evil.exe",
        "https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/../../evil.exe",
        "https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/./v1/SpoolPilot_Setup_alpha.exe",
        "https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/v1/..\\..\\evil.exe",
        "https://github.com:443/jakubwichnera87-byte/SpoolPilot/releases/download/v1/SpoolPilot_Setup_alpha.exe",
        "https://user:pass@github.com/jakubwichnera87-byte/SpoolPilot/releases/download/v1/SpoolPilot_Setup_alpha.exe",
        "https://objects.githubusercontent.com/../evil.exe",
        "https://objects.githubusercontent.com/%2e%2e/evil.exe",
    ]
    for bad in blocked_urls:
        assert updater.is_allowed_download_url(bad) is False, f"Expected blocked URL: {bad}"

    allowed_urls = [
        "https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/v8.2.0/SpoolPilot_Setup_v8.2.0.exe",
        "https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/alpha-latest/SpoolPilot_Setup_alpha.exe",
        "https://objects.githubusercontent.com/github-production-release-asset-2e65be/12345?sig=abc",
    ]
    for good in allowed_urls:
        assert updater.is_allowed_download_url(good) is True, f"Expected allowed URL: {good}"

    async def run_redirect_check():
        start_url = "https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/alpha-latest/SpoolPilot_Setup_alpha.exe"
        evil_loc = "https://github.com/jakubwichnera87-byte/SpoolPilot/../../attacker/evil.exe"

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(302, headers={"location": evil_loc})

        dest = tmp_path / "downloads" / "SpoolPilot_Setup_alpha.exe"
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
            with pytest.raises(ValueError, match="Blocked redirect"):
                await updater._stream_verified_download(start_url, dest, "8.2.0", http_client=client)
        assert not dest.exists()

    asyncio.run(run_redirect_check())




def test_p2_build_info_utf8_bom_and_malformed_github_payloads(isolated_env, tmp_path: Path):
    """P2 regression: build_info.json supports UTF-8 BOM; malformed HTTP 200 JSON & non-int sizes fail safely."""
    _, _, _, updater = isolated_env

    bom_dir = tmp_path / "bom_build_info"
    bom_dir.mkdir()
    (bom_dir / "build_info.json").write_text(
        json.dumps({"version": "8.2.0", "channel": "alpha", "commit_sha": "deadbee", "built_at": "2026-11-28T19:00:00Z"}),
        encoding="utf-8-sig",
    )
    info = updater.get_installed_build_info("8.2.0", base_dir=bom_dir)
    assert info["channel"] == "alpha"
    assert info["commit_sha"] == "deadbee"

    async def run_malformed_checks():
        for ch, endpoint in (("stable", updater.GITHUB_LATEST_API), ("alpha", updater.GITHUB_ALPHA_TAG_API)):
            for bad_body in (None, [], 123):
                updater.clear_release_cache()
                async with _make_mock_client({endpoint: (200, bad_body)}) as client:
                    res = await updater.check_for_updates("8.2.0", force=True, channel=ch, http_client=client)
                    assert res["ok"] is False
                    assert "Invalid GitHub release payload" in res["error"]
                    assert updater._release_cache[ch]["data"] is None

        corrupt_size_payload = {
            "tag_name": "alpha-latest",
            "prerelease": True,
            "published_at": "2026-11-28T19:00:00Z",
            "body": "Build SHA: `cafe123`",
            "assets": [
                {
                    "name": "SpoolPilot_Setup_alpha.exe",
                    "browser_download_url": "https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/alpha-latest/SpoolPilot_Setup_alpha.exe",
                    "size": "corrupt_size",
                },
                {
                    "name": "SpoolPilot-alpha.apk",
                    "browser_download_url": "https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/alpha-latest/SpoolPilot-alpha.apk",
                    "size": True,
                },
            ],
        }
        updater.clear_release_cache()
        async with _make_mock_client({updater.GITHUB_ALPHA_TAG_API: (200, corrupt_size_payload)}) as client:
            res_sz = await updater.check_for_updates("8.2.0", force=True, channel="alpha", http_client=client)
            assert res_sz["ok"] is True
            assert res_sz["assets"]["windows_exe"]["size_bytes"] == 0
            assert res_sz["assets"]["android_apk"]["size_bytes"] == 0

        non_list_assets_payload = {
            "tag_name": "v8.2.0",
            "prerelease": False,
            "published_at": "2026-11-28T19:00:00Z",
            "assets": "not-a-list",
        }
        updater.clear_release_cache()
        async with _make_mock_client({updater.GITHUB_LATEST_API: (200, non_list_assets_payload)}) as client:
            res_nl = await updater.check_for_updates("8.2.0", force=True, channel="stable", http_client=client)
            assert res_nl["ok"] is True
            assert res_nl["assets"]["windows_exe"] is None

    asyncio.run(run_malformed_checks())


def test_p1_ci_workflow_ks_args_and_p2_build_tools_sort_and_installer_iss(tmp_path: Path):
    """P1/P2 regression: CI workflow KS_ARGS array + trap, numeric build-tools sort, and installer.iss AppVersion."""
    repo_root = Path(__file__).resolve().parent.parent

    wf_text = (repo_root / ".github" / "workflows" / "alpha-release.yml").read_text(encoding="utf-8")
    assert "KS_ARGS=()" in wf_text
    assert '"${KS_ARGS[@]}"' in wf_text
    assert "trap 'rm -f /tmp/spoolpilot-alpha.keystore' EXIT" in wf_text
    assert " $KS_ARGS" not in wf_text

    import scripts.build_apk_linux as build_apk_linux

    fake_sdk = tmp_path / "fake_sdk"
    for ver in ("9.0.0", "34.0.0", "35.2.0", "35.10.0", "35.10.0-rc1"):
        vdir = fake_sdk / "build-tools" / ver
        vdir.mkdir(parents=True, exist_ok=True)
        (vdir / "d8").write_text("", encoding="utf-8")
        (vdir / "aapt2").write_text("", encoding="utf-8")
    assert build_apk_linux._find_build_tools(fake_sdk).name == "35.10.0"

    iss_text = (repo_root / "installer.iss").read_text(encoding="utf-8")
    assert "english.LaunchNow=Launch SpoolPilot v{#AppVersion} now" in iss_text
    assert "polish.LaunchNow=Uruchom aplikację SpoolPilot v{#AppVersion} teraz" in iss_text


def test_installed_alpha_defaults_to_alpha_channel_no_false_update(isolated_env, monkeypatch):
    """Regression: installed Alpha .exe on a v9 Stable DB must default to alpha channel and report up-to-date when SHA matches."""
    _, _, main_mod, updater = isolated_env

    monkeypatch.setattr(
        "backend.routers.settings.get_installed_build_info",
        lambda _ver: {
            "version": "10.0.1",
            "channel": "alpha",
            "commit_sha": "890fcae",
            "built_at": "2026-12-15T12:55:00Z",
        },
    )

    seen_channels: list[str] = []

    async def _fake_check_for_updates(**kwargs):
        seen_channels.append(str(kwargs.get("channel")))
        return updater._extract_release_assets(
            {
                "tag_name": "alpha-latest",
                "name": "SpoolPilot Alpha (890fcae)",
                "prerelease": True,
                "published_at": "2026-12-15T12:56:00Z",
                "body": "- **Build SHA:** `890fcae`\n",
                "assets": [
                    {
                        "name": "SpoolPilot_Setup_alpha.exe",
                        "browser_download_url": "https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/alpha-latest/SpoolPilot_Setup_alpha.exe",
                        "size": 12345678,
                    },
                    {
                        "name": "SpoolPilot-alpha.apk",
                        "browser_download_url": "https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/alpha-latest/SpoolPilot-alpha.apk",
                        "size": 300000,
                    },
                ],
            },
            current_version=str(kwargs["current_version"]),
            channel=str(kwargs["channel"]),
            installed_sha=str(kwargs["installed_sha"]),
            installed_built_at=str(kwargs["installed_built_at"]),
            installed_channel=str(kwargs["installed_channel"]),
        )

    monkeypatch.setattr("backend.routers.settings.check_for_updates", _fake_check_for_updates)

    with TestClient(main_mod.app) as client:
        r = client.get("/api/updater/check?force=true")
        assert r.status_code == 200, r.text
        data = r.json()
        assert seen_channels == ["alpha"]
        assert data["update_channel"] == "alpha"
        assert data["update_available"] is False
        assert data["apk_download_url"].endswith("SpoolPilot-alpha.apk")


