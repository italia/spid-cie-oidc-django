from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from spid_cie_oidc.entity.jwks import create_jwk
from spid_cie_oidc.entity.jwtse import verify_jws
from spid_cie_oidc.entity.models import (
    FederationEntityConfiguration,
    FederationHistoricalKey,
)
from spid_cie_oidc.entity.tests.settings import ta_conf_data


class HistoricalKeysTest(TestCase):

    def setUp(self):
        self.url = reverse("oidcfed_historical_keys")
        self.ta_conf = FederationEntityConfiguration.objects.create(**ta_conf_data)

    def _get_registry(self):
        res = Client().get(self.url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Content-Type"], "application/jwk-set+jwt")
        return verify_jws(res.content.decode(), self.ta_conf.jwks_fed[0])

    def test_historical_keys(self):
        jwk = create_jwk()
        FederationHistoricalKey.objects.create(
            entity=self.ta_conf,
            kid=jwk["kid"],
            jwk=jwk,
            inactive_from=timezone.localtime(),
        )
        registry = self._get_registry()
        self.assertEqual(registry["iss"], self.ta_conf.sub)
        self.assertEqual([i["kid"] for i in registry["keys"]], [jwk["kid"]])

    def test_no_historical_keys(self):
        registry = self._get_registry()
        self.assertEqual(registry["iss"], self.ta_conf.sub)
        self.assertEqual(registry["keys"], [])

    def test_unknown_entity(self):
        self.ta_conf.delete()
        self.assertEqual(Client().get(self.url).status_code, 404)
