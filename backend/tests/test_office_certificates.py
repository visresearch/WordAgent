"""Word HTTPS credential lifecycle and macOS trust checks. Never edit the test machine's keychain."""

import asyncio
import os
import ssl
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from fastapi import FastAPI

from app.services.integrations.office_certificates import (
    ensure_localhost_cert,
    generate_localhost_cert,
    is_localhost_leaf,
)
from app.services.integrations.office_server import OfficeServer
from gui.desktop import macos_certificates as mac


def _read(path):
    return x509.load_pem_x509_certificate(path.read_bytes())


def _reissue(cert, key, *, days=365, name=None, legacy=False, ca=False):
    """Reproduce an old SAN-only build or a different certificate in the same directory."""
    original = _read(cert)
    private = serialization.load_pem_private_key(key.read_bytes(), password=None)
    subject = original.subject if not name else x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.now(UTC)
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(private.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=2))
        .not_valid_after(now + timedelta(days=days))
    )
    for extension in original.extensions:
        value = extension.value
        if legacy and not isinstance(value, x509.SubjectAlternativeName):
            continue
        if ca and isinstance(value, x509.BasicConstraints):
            value = x509.BasicConstraints(ca=True, path_length=None)
        builder = builder.add_extension(value, critical=extension.critical)
    cert.write_bytes(builder.sign(private, hashes.SHA256()).public_bytes(serialization.Encoding.PEM))


def test_new_word_certificate_is_a_localhost_server_only_and_reused(tmp_path):
    cert, key = ensure_localhost_cert(tmp_path, macos=True)
    leaf = _read(cert)
    leaf.verify_directly_issued_by(leaf)
    assert leaf.public_key().key_size == 2048
    assert isinstance(leaf.signature_hash_algorithm, hashes.SHA256)
    assert leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value == x509.SubjectAlternativeName(
        [x509.DNSName("localhost")]
    )
    assert list(leaf.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value) == [
        ExtendedKeyUsageOID.SERVER_AUTH
    ]
    assert not leaf.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    assert not leaf.extensions.get_extension_for_class(x509.KeyUsage).value.key_cert_sign
    if os.name == "posix":
        assert key.stat().st_mode & 0o077 == 0
    assert is_localhost_leaf(leaf, key)
    assert ensure_localhost_cert(tmp_path, macos=True) == (cert, key)
    assert _read(cert) == leaf


def test_old_certificate_migrates_on_mac_without_invalidating_other_platforms(tmp_path):
    cert, key = generate_localhost_cert(tmp_path)
    _reissue(cert, key, legacy=True)
    original = cert.read_bytes()
    ensure_localhost_cert(tmp_path, macos=False)
    assert cert.read_bytes() == original
    ensure_localhost_cert(tmp_path, macos=True)
    assert cert.read_bytes() != original
    assert is_localhost_leaf(_read(cert), key)


@pytest.mark.parametrize("problem", ["expired", "missing_key", "corrupt_key", "corrupt_cert", "mismatched_key"])
def test_invalid_app_certificates_are_replaced_before_serving(tmp_path, problem):
    cert, key = generate_localhost_cert(tmp_path)
    if problem == "expired":
        _reissue(cert, key, days=-1)
    elif problem == "missing_key":
        key.unlink()
    elif problem == "corrupt_key":
        key.write_bytes(b"broken")
    elif problem == "corrupt_cert":
        cert.write_bytes(b"broken")
    elif problem == "mismatched_key":
        _, unrelated_key = generate_localhost_cert(tmp_path / "unrelated")
        key.write_bytes(unrelated_key.read_bytes())
    previous = cert.read_bytes()
    ensure_localhost_cert(tmp_path, macos=True)
    assert cert.read_bytes() != previous
    assert is_localhost_leaf(_read(cert), key)


@pytest.mark.parametrize("kind", ["external", "ca", "wrong_key"])
def test_keychain_never_trusts_custom_ca_or_mismatched_certificates(tmp_path, monkeypatch, kind):
    cert, key = generate_localhost_cert(tmp_path)
    if kind == "external":
        _reissue(cert, key, name="custom localhost")
        original = cert.read_bytes()
        ensure_localhost_cert(tmp_path, macos=True)
        assert cert.read_bytes() == original
    elif kind == "ca":
        _reissue(cert, key, ca=True)
    else:
        _, key = generate_localhost_cert(tmp_path / "another")
    command = Mock(return_value=subprocess.CompletedProcess([], 1))
    monkeypatch.setattr(mac, "_security", command)
    with pytest.raises(ValueError, match="localhost"):
        mac.check_word_certificate(cert, key, port=None, install=True)
    assert [call.args[0] for call in command.call_args_list] == ["verify-cert"]


@pytest.mark.parametrize("trusted, install", [(False, False), (True, False), (True, True)])
def test_startup_check_and_repeated_install_do_not_change_trust(tmp_path, monkeypatch, trusted, install):
    cert, key = generate_localhost_cert(tmp_path)
    run = Mock(return_value=subprocess.CompletedProcess([], int(not trusted)))
    monkeypatch.setattr(mac.subprocess, "run", run)
    assert mac.check_word_certificate(cert, key, port=None, install=install) is trusted
    run.assert_called_once()
    args = run.call_args.args[0]
    assert args[:3] == ["/usr/bin/security", "verify-cert", "-c"]
    assert args[4:] == ["-p", "ssl", "-n", "localhost", "-L"]


@pytest.mark.parametrize("result", ["success", "denied", "untrusted", "timeout", "changed"])
def test_macos_install_scopes_trust_and_verifies_exact_certificate(tmp_path, monkeypatch, result):
    cert, key = generate_localhost_cert(tmp_path)
    der = _read(cert).public_bytes(serialization.Encoding.DER)
    keychain = "/Users/Example User/Library/Keychains/login.keychain-db"
    commands = []
    snapshots = set()

    def invoke(command, **options):
        assert command[0] == "/usr/bin/security"
        assert not options.get("shell")
        assert str(key) not in command
        action = command[1]
        commands.append(action)
        if action == "login-keychain":
            assert command[2:] == ["-d", "user"]
            return subprocess.CompletedProcess(command, 0, stdout=f'    "{keychain}"\n')
        path = Path(command[3] if action == "verify-cert" else command[-1])
        assert path.read_bytes() == der
        snapshots.add(path)
        if action == "verify-cert":
            assert command[2:] == ["-c", str(path), "-p", "ssl", "-n", "localhost", "-L"]
            verified = "add-trusted-cert" in commands and result in {"success", "changed"}
            return subprocess.CompletedProcess(command, int(not verified))
        assert command[1:] == [
            "add-trusted-cert",
            "-r",
            "trustRoot",
            "-p",
            "ssl",
            "-s",
            "localhost",
            "-k",
            keychain,
            str(path),
        ]
        if result == "timeout":
            raise subprocess.TimeoutExpired(command, options["timeout"])
        if result == "changed":
            generate_localhost_cert(tmp_path)
        return subprocess.CompletedProcess(command, int(result == "denied"))

    monkeypatch.setattr(mac.subprocess, "run", invoke)
    monkeypatch.setattr(mac.time, "sleep", lambda _: None)
    errors = {"denied": subprocess.CalledProcessError, "timeout": subprocess.TimeoutExpired, "changed": RuntimeError}
    if result in errors:
        with pytest.raises(errors[result]):
            mac.check_word_certificate(cert, key, port=None, install=True)
    else:
        assert mac.check_word_certificate(cert, key, port=None, install=True) is (result == "success")
    assert commands[:3] == ["verify-cert", "login-keychain", "add-trusted-cert"]
    assert commands.count("add-trusted-cert") == 1
    if result not in ("denied", "timeout"):
        assert commands[3:] and set(commands[3:]) == {"verify-cert"}
    assert len(snapshots) == 1 and not next(iter(snapshots)).exists()


def test_macos_install_matches_the_actual_https_listener_before_trust(tmp_path, monkeypatch):
    cert, key = generate_localhost_cert(tmp_path / "live")
    other = generate_localhost_cert(tmp_path / "other")

    async def run():
        server = OfficeServer(FastAPI())
        dist = tmp_path / "dist"
        dist.mkdir()
        port = await server.start(dist, cert, key, 0)
        trust = Mock(return_value=True)
        monkeypatch.setattr(mac, "_trusted", trust)
        try:
            assert await asyncio.to_thread(mac.check_word_certificate, cert, key, port=port)
            with pytest.raises((ssl.SSLCertVerificationError, RuntimeError)):
                await asyncio.to_thread(mac.check_word_certificate, *other, port=port, install=True)
            trust.assert_called_once()
        finally:
            await server.stop()

    asyncio.run(run())


@pytest.mark.skipif(sys.platform != "darwin", reason="Uses Apple's native security verify-cert")
def test_native_macos_accepts_server_profile_with_explicit_test_anchor(tmp_path):
    # This read-only test supplies a test anchor for a single process. No system trust is changed.
    cert, _ = generate_localhost_cert(tmp_path)
    result = mac._security("verify-cert", "-c", str(cert), "-r", str(cert), "-p", "ssl", "-n", "localhost", "-L")
    assert result.returncode == 0, result.stderr
    assert not mac._trusted(cert)
