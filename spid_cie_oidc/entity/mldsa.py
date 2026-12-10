"""Post quantum JOSE signing with ML-DSA under FIPS 204 and RFC 9964.

cryptojwt has no ML-DSA signer and no AKP key, so this module carries the
compact JWS signing and verification and the AKP key handling for the three
ML-DSA parameter sets. It is opt in. The national profile defaults are
untouched, and ML-DSA is reached only when an operator adds one of its
algorithms to SIGNING_ALG_VALUES_SUPPORTED and presents an AKP key.

An AKP key holds its public key in pub and its private seed in priv, both
base64url without padding, and names its algorithm in alg, as RFC 9964
Appendix A shows. Signing is pure ML-DSA over the signing input with an empty
context, which is what RFC 9964 specifies for JOSE.

The signing backend is cryptography, which provides ML-DSA through OpenSSL 3.5
or later. The project already requires cryptography 49, so this adds no
dependency. The import is deferred so the classical path never loads it.
"""
import base64
import hashlib
import json
import logging

logger = logging.getLogger(__name__)

MLDSA_ALG_VALUES_SUPPORTED = ["ML-DSA-44", "ML-DSA-65", "ML-DSA-87"]

AKP_KTY = "AKP"


def is_mldsa_alg(alg: str) -> bool:
    return alg in MLDSA_ALG_VALUES_SUPPORTED


def _b64url_decode(data: str) -> bytes:
    padded = f"{data}{'=' * (-len(data) % 4)}"
    return base64.urlsafe_b64decode(padded)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _key_classes(alg: str):
    try:
        from cryptography.hazmat.primitives.asymmetric import mldsa
    except ImportError as e:  # pragma: no cover
        raise RuntimeError(
            "ML-DSA signing needs cryptography with OpenSSL 3.5 or later."
        ) from e
    classes = {
        "ML-DSA-44": (mldsa.MLDSA44PrivateKey, mldsa.MLDSA44PublicKey),
        "ML-DSA-65": (mldsa.MLDSA65PrivateKey, mldsa.MLDSA65PublicKey),
        "ML-DSA-87": (mldsa.MLDSA87PrivateKey, mldsa.MLDSA87PublicKey),
    }
    if alg not in classes:
        raise ValueError(f"{alg} is not an ML-DSA algorithm")
    return classes[alg]


def akp_thumbprint(jwk_dict: dict) -> str:
    """RFC 9964 kid: the SHA-256 thumbprint over alg, kty and pub."""
    members = {"alg": jwk_dict["alg"], "kty": AKP_KTY, "pub": jwk_dict["pub"]}
    canonical = json.dumps(members, separators=(",", ":"), sort_keys=True).encode()
    return _b64url_encode(hashlib.sha256(canonical).digest())


def private_key_from_akp(jwk_dict: dict):
    alg = jwk_dict["alg"]
    priv_cls, _ = _key_classes(alg)
    if "priv" not in jwk_dict:
        raise ValueError("AKP private key is missing priv")
    return priv_cls.from_seed_bytes(_b64url_decode(jwk_dict["priv"]))


def public_key_from_akp(jwk_dict: dict):
    alg = jwk_dict["alg"]
    _, pub_cls = _key_classes(alg)
    if "pub" not in jwk_dict:
        raise ValueError("AKP public key is missing pub")
    return pub_cls.from_public_bytes(_b64url_decode(jwk_dict["pub"]))


def public_akp_jwk(jwk_dict: dict) -> dict:
    """The public half of an AKP key, pub and alg only, with a kid."""
    out = {"kty": AKP_KTY, "alg": jwk_dict["alg"], "pub": jwk_dict["pub"]}
    out["kid"] = jwk_dict.get("kid") or akp_thumbprint(out)
    return out


def create_mldsa_jws(
    payload: dict, jwk_dict: dict, alg: str, protected: dict = None
) -> str:
    if jwk_dict.get("kty") != AKP_KTY:
        raise ValueError("ML-DSA signing needs an AKP key")
    if jwk_dict.get("alg") not in (None, alg):
        raise ValueError("the AKP key alg does not match the requested alg")
    signer = private_key_from_akp({**jwk_dict, "alg": alg})

    header = dict(protected or {})
    header["alg"] = alg
    header.setdefault("kid", jwk_dict.get("kid") or akp_thumbprint({**jwk_dict, "alg": alg}))

    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode())
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode())
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")

    signature = signer.sign(signing_input)
    return f"{header_b64}.{payload_b64}.{_b64url_encode(signature)}"


def verify_mldsa_jws(jws: str, pub_jwk: dict) -> dict:
    parts = jws.split(".")
    if len(parts) != 3:
        raise ValueError("an ML-DSA JWS must have three parts")
    header_b64, payload_b64, signature_b64 = parts

    header = json.loads(_b64url_decode(header_b64))
    alg = header.get("alg")
    if not is_mldsa_alg(alg):
        raise ValueError(f"{alg} is not an ML-DSA algorithm")
    if pub_jwk.get("kty") != AKP_KTY:
        raise ValueError("ML-DSA verification needs an AKP key")
    if pub_jwk.get("alg") not in (None, alg):
        raise ValueError("the AKP key alg does not match the JWS alg")
    if header.get("kid") and pub_jwk.get("kid") and header["kid"] != pub_jwk["kid"]:
        raise ValueError(f"kid error: {header['kid']} != {pub_jwk['kid']}")

    verifier = public_key_from_akp({**pub_jwk, "alg": alg})
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = _b64url_decode(signature_b64)

    from cryptography.exceptions import InvalidSignature

    try:
        verifier.verify(signature, signing_input)
    except InvalidSignature as e:
        raise ValueError("ML-DSA signature verification failed") from e

    return json.loads(_b64url_decode(payload_b64))
