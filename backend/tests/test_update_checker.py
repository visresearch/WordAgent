import json
import ssl
from io import BytesIO
from urllib.error import HTTPError, URLError

import pytest

from gui.update import release

API_URLS = ("https://official.example/releases?per_page=100", "https://mirror.example/releases?per_page=100")
RELEASE_URL = "https://github.com/visresearch/WordAgent/releases"
RELEASE = json.dumps([{"tag_name": " v0.6.2 ", "html_url": "https://mirror.example/download"}]).encode()


class ApiResponse(BytesIO):
    headers = {}


def install_responses(monkeypatch, responses):
    requests = []

    def open_url(request, timeout, *, context):
        assert context is release._tls_context()
        requests.append(request.full_url)
        assert timeout == 8
        assert request.get_header("Accept") == "application/vnd.github+json"
        response = responses[len(requests) - 1]
        if isinstance(response, Exception):
            raise response
        return ApiResponse(response) if isinstance(response, bytes) else response

    monkeypatch.setattr(release, "urlopen", open_url)
    return requests


def test_official_success_does_not_request_mirror(monkeypatch):
    requests = install_responses(monkeypatch, [RELEASE])
    result = release.check_latest_release(API_URLS, release_url=RELEASE_URL)
    assert requests == [API_URLS[0]]
    assert result == {"ok": True, "latest_tag": "v0.6.2", "latest_url": RELEASE_URL, "error": ""}


@pytest.mark.parametrize(
    "failure",
    [
        URLError("connection refused"),
        TimeoutError("timed out"),
        HTTPError(API_URLS[0], 403, "rate limited", {}, None),
        b"<html>proxy landing page</html>",
        b"\xff",
        b"[]",
        b"null",
        b"{}",
        b'{"tag_name": ""}',
        b'{"tag_name": "unknown"}',
        b'{"tag_name": 123}',
    ],
)
def test_failed_or_invalid_response_tries_next_api(monkeypatch, failure):
    requests = install_responses(monkeypatch, [failure, RELEASE])
    result = release.check_latest_release(API_URLS, release_url=RELEASE_URL)
    assert requests == list(API_URLS)
    assert result["ok"] is True
    assert result["latest_tag"] == "v0.6.2"
    assert result["latest_url"] == RELEASE_URL
    assert result["error"] == ""


def test_all_apis_fail_without_reporting_latest_version(monkeypatch):
    requests = install_responses(monkeypatch, [TimeoutError("timed out"), b"{}"])
    result = release.check_latest_release(API_URLS, release_url=RELEASE_URL)
    assert requests == list(API_URLS)
    assert result["ok"] is False
    assert result["latest_tag"] == ""
    assert all(url in result["error"] for url in API_URLS)


@pytest.mark.parametrize(("tags", "expected"), [
    (["v0.7.0-beta.2", "v0.6.4", "v0.7.0-beta.10"], "v0.7.0-beta.10"),
    (["v0.7.0-beta.10", "v0.7.0", "v0.7.0-rc.1"], "v0.7.0"),
])
def test_highest_published_version_including_betas(monkeypatch, tags, expected):
    rows = [{"tag_name": tag, "prerelease": "-" in tag} for tag in tags]
    rows.extend([{"tag_name": "v2.0", "draft": True}, {"tag_name": "nightly"}])
    install_responses(monkeypatch, [json.dumps(rows).encode()])
    assert release.check_latest_release()["latest_tag"] == expected


def test_release_list_pagination_keeps_the_highest_version(monkeypatch):
    first = ApiResponse(b'[{"tag_name": "v1.0"}]')
    first.headers = {"Link": '<some-url>; rel="next"'}
    requests = install_responses(monkeypatch, [first, b'[{"tag_name": "v2.0-beta.1"}]'])
    assert release.check_latest_release()["latest_tag"] == "v2.0-beta.1"
    assert requests == [release.RELEASES_API, release.RELEASES_API + "&page=2"]


def test_published_index_fallback_includes_beta(monkeypatch):
    requests = install_responses(monkeypatch, [TimeoutError(), URLError("blocked"),
                                              b'[{"tag_name":"v1.0-beta.1","prerelease":true}]'])
    assert release.check_latest_release()["latest_tag"] == "v1.0-beta.1"
    assert requests == list(release.CHECK_URLS)


@pytest.mark.parametrize("mirror_resumes", [True, False])
def test_update_with_blocked_github_uses_publisher_digest_and_mirror(monkeypatch, tmp_path, mirror_resumes):
    import hashlib

    data = b"official package contents"
    asset = {"name": "app.zip", "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest()}
    published = json.dumps([{"tag_name": "v1.2-beta.2", "prerelease": True, "assets": [asset]}]).encode()
    untrusted = json.dumps([{"tag_name": "v1.2-beta.2", "prerelease": True, "assets": [{**asset, "digest": "sha256:" + "0" * 64}]}]).encode()
    official = f"{release.REPOSITORY}/releases/download/v1.2-beta.2/app.zip"
    mirror = "https://gh-proxy.com/" + official
    seen = []

    class Body(BytesIO):
        status = 200

    def fetch(request, timeout, *, context):
        assert context is release._tls_context()
        url = request.full_url
        offset = request.get_header("Range")
        seen.append((url, offset))
        if url == release.RELEASES_API:
            raise URLError("cannot connect")
        if url == "https://gh-proxy.com/" + release.RELEASES_API:
            return ApiResponse(untrusted)
        if url == release.PUBLISHED_RELEASES:
            return ApiResponse(published)
        if url == official:
            if not offset:
                return Body(data[:5])
            raise TimeoutError("direct download interrupted")
        assert url == mirror and offset == "bytes=5-"
        if not mirror_resumes:
            return Body(data)
        body = Body(data[5:])
        body.status = 206
        body.headers = {"Content-Range": f"bytes 5-{len(data) - 1}/{len(data)}"}
        return body

    monkeypatch.setattr(release, "urlopen", fetch)
    checked = release.check_latest_release()
    assert checked["ok"]
    actual = release.download_asset(checked["latest_tag"], "app.zip", tmp_path, lambda: None, lambda n: None)
    assert actual.read_bytes() == data
    assert seen == [(release.RELEASES_API, None), ("https://gh-proxy.com/" + release.RELEASES_API, None),
                    (release.RELEASES_API, None), (release.PUBLISHED_RELEASES, None),
                    (official, None), (official, "bytes=5-"), (mirror, "bytes=5-")]


@pytest.mark.parametrize("cancel, tampered", [(True, False), (False, True), (False, False)])
def test_direct_error_falls_back_without_installing_bad_or_cancelled_bytes(monkeypatch, tmp_path, cancel, tampered):
    import hashlib

    data = b"installer"
    asset = {"name": "app.exe", "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
             "browser_download_url": "https://unexpected.example/app.exe"}
    monkeypatch.setattr(release, "_release", lambda url, check_cancel: ("v1", {"assets": [asset]}))
    direct = release.REPOSITORY + "/releases/download/v1/app.exe"
    calls = []

    class Body(BytesIO):
        status = 200

    class Cancelled(Exception):
        pass

    def fetch(request, timeout, *, context):
        assert context is release._tls_context()
        calls.append(request.full_url)
        if request.full_url == direct:
            raise HTTPError(direct, 403, "blocked", {}, None)
        assert request.full_url == "https://gh-proxy.com/" + direct
        return Body(b"x" * len(data) if tampered else data)

    def check_cancel():
        if cancel and calls:
            raise Cancelled

    monkeypatch.setattr(release, "urlopen", fetch)
    args = ("v1", "app.exe", tmp_path, check_cancel, lambda n: None)
    if cancel or tampered:
        with pytest.raises(Cancelled if cancel else ValueError):
            release.download_asset(*args)
        assert list(tmp_path.iterdir()) == []
    else:
        assert release.download_asset(*args).read_bytes() == data
    assert calls == ([direct] if cancel else [direct, "https://gh-proxy.com/" + direct])


def test_updater_loads_trusted_roots_with_empty_system_store(monkeypatch):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    assert not context.get_ca_certs()
    monkeypatch.setattr(ssl, "create_default_context", lambda: context)
    loaded = release._tls_context.__wrapped__()
    assert loaded is context
    assert loaded.get_ca_certs()
    assert loaded.check_hostname
    assert loaded.verify_mode == ssl.CERT_REQUIRED
