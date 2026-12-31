"""Plays the phone's part of the protocol."""

import hashlib
import hmac
import json
import secrets

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from agenteller.encoding import base64url, from_base64url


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


class PasswordProof:
    """Knows the password. Written from docs/protocol.md, apart from the server's code."""

    def __init__(self, password: str, challenge: dict, fingerprint: bytes):
        salt, nonce = from_base64url(challenge["salt"]), secrets.token_bytes(32)
        slow = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
        text = b"agent-password-v1" + salt + from_base64url(challenge["nonce"]) + nonce + fingerprint
        client_key = hmac.digest(slow, b"Client Key", "sha256")
        signature = hmac.digest(hashlib.sha256(client_key).digest(), text, "sha256")
        proof = bytes(a ^ b for a, b in zip(client_key, signature, strict=True))
        self.message = {"nonce": base64url(nonce), "proof": base64url(proof)}
        self.expected = base64url(hmac.digest(hmac.digest(slow, b"Server Key", "sha256"), text, "sha256"))
