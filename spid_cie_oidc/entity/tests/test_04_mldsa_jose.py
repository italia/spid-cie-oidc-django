import json
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase

from spid_cie_oidc.entity import jwtse, mldsa

VECTORS = json.loads(
    (Path(__file__).parent / "mldsa_jose_vectors.json").read_text()
)["cases"]


def _akp_private_jwk(alg: str) -> dict:
    from cryptography.hazmat.primitives.asymmetric import mldsa as c

    cls = {
        "ML-DSA-44": c.MLDSA44PrivateKey,
        "ML-DSA-65": c.MLDSA65PrivateKey,
        "ML-DSA-87": c.MLDSA87PrivateKey,
    }[alg]
    priv = cls.generate()
    pub = priv.public_key()
    jwk = {
        "kty": "AKP",
        "alg": alg,
        "pub": mldsa._b64url_encode(pub.public_bytes_raw()),
        "priv": mldsa._b64url_encode(priv.private_bytes_raw()),
    }
    jwk["kid"] = mldsa.akp_thumbprint(jwk)
    return jwk


class MlDsaJoseTest(TestCase):

    def test_round_trip_every_parameter_set(self):
        payload = {"iss": "https://op.example.it", "sub": "1234"}
        for alg in mldsa.MLDSA_ALG_VALUES_SUPPORTED:
            jwk = _akp_private_jwk(alg)
            jws = mldsa.create_mldsa_jws(payload, jwk, alg)
            self.assertEqual(jws.count("."), 2)
            out = mldsa.verify_mldsa_jws(jws, mldsa.public_akp_jwk(jwk))
            self.assertEqual(out, payload)

    def test_header_carries_alg_and_kid(self):
        jwk = _akp_private_jwk("ML-DSA-65")
        jws = mldsa.create_mldsa_jws({"a": 1}, jwk, "ML-DSA-65")
        header = json.loads(mldsa._b64url_decode(jws.split(".")[0]))
        self.assertEqual(header["alg"], "ML-DSA-65")
        self.assertEqual(header["kid"], jwk["kid"])

    def test_a_flipped_signature_byte_is_rejected(self):
        jwk = _akp_private_jwk("ML-DSA-44")
        jws = mldsa.create_mldsa_jws({"a": 1}, jwk, "ML-DSA-44")
        head, payload, sig = jws.split(".")
        raw = bytearray(mldsa._b64url_decode(sig))
        raw[0] ^= 0x01
        tampered = f"{head}.{payload}.{mldsa._b64url_encode(bytes(raw))}"
        with self.assertRaises(ValueError):
            mldsa.verify_mldsa_jws(tampered, mldsa.public_akp_jwk(jwk))

    def test_a_different_key_is_rejected(self):
        jwk = _akp_private_jwk("ML-DSA-44")
        other = _akp_private_jwk("ML-DSA-44")
        jws = mldsa.create_mldsa_jws({"a": 1}, jwk, "ML-DSA-44")
        with self.assertRaises(ValueError):
            mldsa.verify_mldsa_jws(jws, mldsa.public_akp_jwk(other))

    def test_a_tampered_payload_is_rejected(self):
        jwk = _akp_private_jwk("ML-DSA-65")
        jws = mldsa.create_mldsa_jws({"sub": "1234"}, jwk, "ML-DSA-65")
        head, _payload, sig = jws.split(".")
        forged = mldsa._b64url_encode(json.dumps({"sub": "9999"}).encode())
        with self.assertRaises(ValueError):
            mldsa.verify_mldsa_jws(f"{head}.{forged}.{sig}", mldsa.public_akp_jwk(jwk))

    def test_a_non_mldsa_alg_is_refused_by_the_verifier(self):
        with self.assertRaises(ValueError):
            mldsa.verify_mldsa_jws("eyJhbGciOiJSUzI1NiJ9.eyJhIjoxfQ.AA", {"kty": "AKP"})

    def test_cross_implementation_against_an_openssl_corpus(self):
        from cryptography.hazmat.primitives.asymmetric import mldsa as c
        from cryptography.exceptions import InvalidSignature

        pub_cls = {
            "ML-DSA-44": c.MLDSA44PublicKey,
            "ML-DSA-65": c.MLDSA65PublicKey,
            "ML-DSA-87": c.MLDSA87PublicKey,
        }
        checked = 0
        for case in VECTORS:
            pub = pub_cls[case["scheme"]].from_public_bytes(
                bytes.fromhex(case["public_key"])
            )
            try:
                pub.verify(
                    bytes.fromhex(case["signature"]), bytes.fromhex(case["message"])
                )
                rejected = False
            except (InvalidSignature, ValueError):
                rejected = True
            must_reject = case["expected"] in ("reject", "invalid", "fail")
            self.assertEqual(rejected, must_reject, case["name"])
            checked += 1
        self.assertGreaterEqual(checked, 12)

    def test_jwtse_routes_mldsa_when_the_algorithm_is_enabled(self):
        jwk = _akp_private_jwk("ML-DSA-65")
        payload = {"iss": "https://op.example.it"}
        enabled = jwtse.SIGNING_ALG_VALUES_SUPPORTED + ["ML-DSA-65"]
        with patch.object(jwtse, "SIGNING_ALG_VALUES_SUPPORTED", enabled):
            jws = jwtse.create_jws(payload, jwk, alg="ML-DSA-65")
            out = jwtse.verify_jws(jws, mldsa.public_akp_jwk(jwk))
        self.assertEqual(out, payload)

    def test_jwtse_refuses_mldsa_when_it_is_not_enabled(self):
        from cryptojwt.exception import UnsupportedAlgorithm

        jwk = _akp_private_jwk("ML-DSA-65")
        jws = mldsa.create_mldsa_jws({"a": 1}, jwk, "ML-DSA-65")
        with patch.object(
            jwtse, "SIGNING_ALG_VALUES_SUPPORTED", ["RS256", "ES256"]
        ):
            with self.assertRaises(UnsupportedAlgorithm):
                jwtse.verify_jws(jws, mldsa.public_akp_jwk(jwk))
