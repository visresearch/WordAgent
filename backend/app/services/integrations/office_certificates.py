"""Word 本机 HTTPS 证书的创建、复用和迁移。系统信任只由桌面端显式申请。"""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from app.core.logging import get_logger

logger = get_logger(__name__)

_SUBJECT = x509.Name(
    [
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "WenCe AI"),
        x509.NameAttribute(NameOID.COMMON_NAME, "localhost"),
    ]
)
_LOCALHOST = x509.SubjectAlternativeName([x509.DNSName("localhost")])
_SERVER_AUTH = x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH])
_LEAF = x509.BasicConstraints(ca=False, path_length=None)
_KEY_USAGE = x509.KeyUsage(
    digital_signature=True,
    content_commitment=False,
    key_encipherment=True,
    data_encipherment=False,
    key_agreement=False,
    key_cert_sign=False,
    crl_sign=False,
    encipher_only=False,
    decipher_only=False,
)


def _replace_file(path: Path, contents: bytes) -> None:
    # 在目标目录创建仅当前用户可读写的临时文件，避免私钥短暂暴露或写入半个文件。
    pending = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            pending = Path(stream.name)
            stream.write(contents)
        pending.replace(path)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def generate_localhost_cert(directory: Path) -> tuple[Path, Path]:
    """生成仅适用于 localhost 的自签名 TLS 服务器证书，不授予签发其他证书的权限。"""
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    cert_path = directory / "localhost.crt"
    key_path = directory / "localhost-key.pem"
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(_SUBJECT)
        .issuer_name(_SUBJECT)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(_LOCALHOST, critical=False)
        .add_extension(_LEAF, critical=True)
        .add_extension(_KEY_USAGE, critical=True)
        .add_extension(_SERVER_AUTH, critical=False)
        .sign(key, hashes.SHA256())
    )
    _replace_file(
        key_path,
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
    )
    _replace_file(cert_path, cert.public_bytes(serialization.Encoding.PEM))
    return cert_path, key_path


def _is_current(cert: x509.Certificate) -> bool:
    now = datetime.now(UTC)
    if hasattr(cert, "not_valid_before_utc"):
        return cert.not_valid_before_utc <= now < cert.not_valid_after_utc
    # cryptography 41 的时间字段是无时区的 UTC。
    return cert.not_valid_before <= now.replace(tzinfo=None) < cert.not_valid_after


def is_localhost_leaf(cert: x509.Certificate, key_path: Path, *, allow_legacy: bool = False) -> bool:
    """校验签名、密钥配对、时间和用途，阻止把任意替换的证书加入钥匙串。"""
    if cert.subject != _SUBJECT or cert.issuer != _SUBJECT or not _is_current(cert):
        return False
    try:
        key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
        if not isinstance(key, rsa.RSAPrivateKey) or key.key_size < 2048:
            return False
        public_key = cert.public_key()
        if not isinstance(public_key, rsa.RSAPublicKey) or not isinstance(cert.signature_hash_algorithm, hashes.SHA256):
            return False
        if key.public_key().public_numbers() != public_key.public_numbers():
            return False
        cert.verify_directly_issued_by(cert)
        extensions = cert.extensions
        if extensions.get_extension_for_class(x509.SubjectAlternativeName).value != _LOCALHOST:
            return False
        # 旧版证书仅有 SAN。非 macOS 用户原有的有效信任不受升级影响。
        if allow_legacy and len(extensions) == 1:
            return True
        return (
            extensions.get_extension_for_class(x509.BasicConstraints).value == _LEAF
            and extensions.get_extension_for_class(x509.ExtendedKeyUsage).value == _SERVER_AUTH
            and extensions.get_extension_for_class(x509.KeyUsage).value == _KEY_USAGE
        )
    except (ValueError, TypeError, InvalidSignature, UnsupportedAlgorithm, x509.ExtensionNotFound):
        return False


def ensure_localhost_cert(directory: Path, *, macos: bool) -> tuple[Path, Path]:
    """在服务启动前更新旧版 Mac 证书及无效的应用证书，保留用户自备的证书。"""
    cert_path = directory / "localhost.crt"
    key_path = directory / "localhost-key.pem"
    if cert_path.exists():
        try:
            cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        except ValueError:
            logger.warning("Word 本机 HTTPS 证书文件损坏，需要重新生成")
        else:
            if cert.subject != _SUBJECT or cert.issuer != _SUBJECT:
                return cert_path, key_path
            if key_path.exists() and is_localhost_leaf(cert, key_path, allow_legacy=not macos):
                return cert_path, key_path
            logger.info("更新 Word 本机 HTTPS 证书，需重新确认系统信任")
    return generate_localhost_cert(directory)
