"""The server's own certificate. Devices recognize the server by its fingerprint."""

import base64
import hashlib
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID


@dataclass(frozen=True)
class Certificate:
    """`file` holds both the certificate and its private key."""

    file: Path
    fingerprint: bytes

    @property
    def code(self) -> str:
        """The first 80 bits, for a person to compare, such as 7KQ2-M5XF-4TRB-W3HN."""
        text = base64.b32encode(self.fingerprint[:10]).decode()
        return "-".join(text[i : i + 4] for i in range(0, 16, 4))


def load_or_create(file: Path) -> Certificate:
    if not file.exists():
        _create(file)
    certificate = x509.load_pem_x509_certificate(file.read_bytes())
    der = certificate.public_bytes(serialization.Encoding.DER)
    return Certificate(file, hashlib.sha256(der).digest())


def _create(file: Path) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Agenteer")])
    start = datetime.now(UTC) - timedelta(days=1)  # in case a device's clock is behind
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(start)
        .not_valid_after(start + timedelta(days=20 * 365))
        .sign(key, hashes.SHA256())
    )
    pem = certificate.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    # Written under another name first, so a crash can't leave half a certificate.
    unfinished = file.with_suffix(".new")
    unfinished.unlink(missing_ok=True)
    with open(os.open(unfinished, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as output:
        output.write(pem)
    unfinished.rename(file)
