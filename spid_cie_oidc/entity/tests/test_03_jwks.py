import json
from unittest.mock import patch

from django.test import TestCase
from pydantic import ValidationError
from spid_cie_oidc.entity.schemas.jwks import JwksCie, JwksSpid
from spid_cie_oidc.entity.tests.jwks_settings import (
    JWKS,
    JWKS_WITH_N_AND_EC_NO_CORRECT,
    JWKS_WITH_X_AND_RSA_NO_CORRECT,
)
from spid_cie_oidc.entity.utils import get_jwks


class JwksTest(TestCase):
    def test_jwks_spid(self):
        JwksSpid(**JWKS)

    def test_jwks_cie(self):
        JwksCie(**JWKS)

    def test_jwks_with_n_and_ec_no_correct(self):
        with self.assertRaises(ValidationError):
            JwksSpid(**JWKS_WITH_N_AND_EC_NO_CORRECT)

    def test_jwks_with_e_and_rsa_no_correct(self):
        with self.assertRaises(ValidationError):
            JwksCie(**JWKS_WITH_X_AND_RSA_NO_CORRECT)


class GetJwksTest(TestCase):
    metadata = {"jwks_uri": "https://rp.example.org/jwks.json"}

    @patch("spid_cie_oidc.entity.utils.get_http_url")
    def test_jwks_uri_returns_the_keys(self, mocked):
        mocked.return_value = [json.dumps({"keys": [{"kid": "a"}]})]
        self.assertEqual(get_jwks(self.metadata), [{"kid": "a"}])

    @patch("spid_cie_oidc.entity.utils.get_http_url")
    def test_jwks_uri_with_an_unusable_document(self, mocked):
        for document in ("not json", "{}", "[]"):
            mocked.return_value = [document]
            self.assertEqual(get_jwks(self.metadata), [])
