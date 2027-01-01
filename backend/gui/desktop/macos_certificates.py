"""使用 macOS 的 SSL 策略检查 Word 本地证书。仅显式安装时写入用户信任设置。"""

import socket
import ssl
import subprocess
import time
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding

from app.services.integrations.office_certificates import is_localhost_leaf


def _security(*args: str, timeout: int = 10) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["/usr/bin/security", *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
        check=False,
    )


def _login_keychain() -> str:
    result = _security("login-keychain", "-d", "user")
    result.check_returncode()
    path = result.stdout.strip().strip('"')
    if not PurePosixPath(path).is_absolute():
        raise RuntimeError("macOS did not return a login keychain")
    return path


def _matches_listener(cert: x509.Certificate, port: int) -> bool:
    """确认正在运行的 Word 服务持有这张证书。系统信任由 security 独立验证。"""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=cert.public_bytes(Encoding.PEM).decode("ascii"))
    context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    with (
        socket.create_connection(("127.0.0.1", port), timeout=4) as sock,
        context.wrap_socket(sock, server_hostname="localhost") as tls,
    ):
        return tls.getpeercert(binary_form=True) == cert.public_bytes(Encoding.DER)


def _trusted(cert_path: Path) -> bool:
    # 不传 -r（临时根证书）或 -N（忽略钥匙串），只接受系统对 localhost 的真实验证结果。
    return _security("verify-cert", "-c", str(cert_path), "-p", "ssl", "-n", "localhost", "-L").returncode == 0


def check_word_certificate(cert_path: Path, key_path: Path, *, port: int | None, install: bool = False) -> bool:
    """验证或安装当前证书。在后台线程执行，授权对话框完全由 macOS 管理。"""
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    if port is not None and not _matches_listener(cert, port):
        raise RuntimeError("The Word HTTPS listener uses a different certificate")

    # 从内存序列化已检查的单张证书。即使原始 PEM 被替换或附带证书链，也只传这一张。
    with TemporaryDirectory(prefix="wence-word-") as tmp:
        snapshot = Path(tmp) / "localhost.cer"
        snapshot.write_bytes(cert.public_bytes(Encoding.DER))
        if _trusted(snapshot):
            return True
        if not install:
            return False
        if not is_localhost_leaf(cert, key_path):
            raise ValueError("Only the application's own localhost server certificate can be installed")

        # 自签名证书使用 trustRoot。限定 SSL 和 localhost，不修改管理员域，不允许证书错误。
        result = _security(
            "add-trusted-cert",
            "-r",
            "trustRoot",
            "-p",
            "ssl",
            "-s",
            "localhost",
            "-k",
            _login_keychain(),
            str(snapshot),
            timeout=120,
        )
        result.check_returncode()
        # 信任变更可能稍后才对新进程可见，重试验证不会重复请求授权。
        for delay in (0, 0.25, 0.75):
            if delay:
                time.sleep(delay)
            if _trusted(snapshot):
                if x509.load_pem_x509_certificate(cert_path.read_bytes()) != cert:
                    raise RuntimeError("Word's certificate changed during authorization")
                return True
        return False
