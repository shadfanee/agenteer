"""Plays the phone's part of the protocol."""

import hashlib
import json

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from agenteer.encoding import base64url, from_base64url


class Key:
    def __init__(self):
        self.private = ec.generate_private_key(ec.SECP256R1())
        point = serialization.PublicFormat.UncompressedPoint
        self.public = self.private.public_key().public_bytes(serialization.Encoding.X962, point)

    def login(self, nonce: str, fingerprint: bytes, **extra) -> dict:
        text = b"agent-login-v1" + from_base64url(nonce) + fingerprint
        signature = self.private.sign(text, ec.ECDSA(hashes.SHA256()))
        return {"type": "login", "public_key": base64url(self.public), "signature": base64url(signature), **extra}


def read_token(token: str) -> dict:
    return json.loads(from_base64url(token))


def fingerprint_of(der: bytes) -> bytes:
    return hashlib.sha256(der).digest()
