import base64
from typing import Optional, Union
from urllib.parse import urlparse

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from datetime import timedelta

from django.conf import settings
from django.utils import timezone


def _name_attr(oid_name: str, value: str) -> x509.NameAttribute:
    return x509.NameAttribute(getattr(NameOID, oid_name), value)


def _issuer_name_from_settings() -> x509.Name:
    return x509.Name(
        [
            _name_attr("COUNTRY_NAME", settings.X509_COUNTRY_NAME),
            _name_attr("STATE_OR_PROVINCE_NAME", settings.X509_STATE_OR_PROVINCE_NAME),
            _name_attr("LOCALITY_NAME", settings.X509_LOCALITY_NAME),
            _name_attr("ORGANIZATION_NAME", settings.X509_ORGANIZATION_NAME),
            _name_attr("COMMON_NAME", settings.X509_COMMON_NAME),
        ]
    )


def _issuer_name_from_cert(ca_cert: x509.Certificate) -> x509.Name:
    return ca_cert.subject


def _subject_name_from_data(subject_data: dict) -> tuple[x509.Name, str]:
    if subject_data.get("X509_COMMON_NAME"):
        cn = subject_data["X509_COMMON_NAME"]
    else:
        cn = getattr(settings, "X509_COMMON_NAME")

    attrs = [_name_attr("COMMON_NAME", cn)]
    for field, oid in (
        ("COUNTRY_NAME", "COUNTRY_NAME"),
        ("X509_STATE_OR_PROVINCE_NAME", "STATE_OR_PROVINCE_NAME"),
        ("X509_LOCALITY_NAME", "LOCALITY_NAME"),
        ("X509_ORGANIZATION_NAME", "ORGANIZATION_NAME"),
    ):
        if subject_data.get(field):
            attrs.append(_name_attr(oid, subject_data[field]))
    return x509.Name(attrs), cn


def _san_from_data(cn: str, subject_data: dict) -> x509.SubjectAlternativeName:
    names: list = [x509.DNSName(cn)]
    entity_id = subject_data.get("entity_id")
    if entity_id:
        names.append(x509.UniformResourceIdentifier(entity_id))
    for dns in subject_data.get("dns_names") or []:
        if dns and dns != cn:
            names.append(x509.DNSName(dns))
    return x509.SubjectAlternativeName(names)


def _key_usage(is_ca_or_int: bool) -> x509.KeyUsage:
    if is_ca_or_int:
        return x509.KeyUsage(
            digital_signature=True,
            content_commitment=False,
            key_encipherment=False,
            data_encipherment=False,
            key_agreement=False,
            key_cert_sign=True,
            crl_sign=True,
            encipher_only=False,
            decipher_only=False,
        )
    return x509.KeyUsage(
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


def load_pem_private_key(data: Union[str, bytes]):
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return serialization.load_pem_private_key(raw, password=None)


def load_pem_certificate(data: Union[str, bytes]) -> x509.Certificate:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return x509.load_pem_x509_certificate(raw)


def load_pem_csr(data: Union[str, bytes]) -> x509.CertificateSigningRequest:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return x509.load_pem_x509_csr(raw)


class X509Issuer:
    """Build and sign an X.509 certificate (leaf or CA)."""

    def __init__(
        self,
        private_key,
        public_key,
        subject_data: Optional[dict] = None,
        is_ca_or_int: bool = False,
        path_length: Union[int, None] = None,
        crl_distribution_url: Optional[str] = None,
        issuer_certificate: Optional[x509.Certificate] = None,
        serial_number: Optional[int] = None,
    ) -> None:
        subject_data = subject_data or {}
        subject_name, cn = _subject_name_from_data(subject_data)
        issuer_name = (
            _issuer_name_from_cert(issuer_certificate)
            if issuer_certificate is not None
            else _issuer_name_from_settings()
        )

        basic_constraints = {"ca": is_ca_or_int, "path_length": path_length}
        builder = (
            x509.CertificateBuilder()
            .issuer_name(issuer_name)
            .subject_name(subject_name)
            .public_key(public_key)
            .serial_number(serial_number or x509.random_serial_number())
            .not_valid_before(
                getattr(settings, "X509_NOT_VALID_BEFORE", None)
                or subject_data.get("X509_NOT_VALID_BEFORE")
                or (timezone.localtime() - timedelta(minutes=12))
            )
            .not_valid_after(
                getattr(settings, "X509_NOT_VALID_AFTER", None)
                or subject_data.get("X509_NOT_VALID_AFTER")
                or (timezone.localtime() + timedelta(days=365))
            )
            .add_extension(x509.BasicConstraints(**basic_constraints), critical=True)
            .add_extension(_key_usage(is_ca_or_int), critical=True)
            .add_extension(_san_from_data(cn, subject_data), critical=False)
        )

        if not is_ca_or_int:
            builder = builder.add_extension(
                x509.ExtendedKeyUsage(
                    [
                        ExtendedKeyUsageOID.CLIENT_AUTH,
                        ExtendedKeyUsageOID.SERVER_AUTH,
                    ]
                ),
                critical=False,
            )

        cdp_url = crl_distribution_url or getattr(settings, "X509_CRL_URL", None)
        if cdp_url:
            builder = builder.add_extension(
                x509.CRLDistributionPoints(
                    [
                        x509.DistributionPoint(
                            full_name=[x509.UniformResourceIdentifier(cdp_url)],
                            relative_name=None,
                            reasons=None,
                            crl_issuer=None,
                        )
                    ]
                ),
                critical=False,
            )

        if issuer_certificate is not None:
            builder = builder.add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(
                    issuer_certificate.public_key()
                ),
                critical=False,
            )
        builder = builder.add_extension(
            x509.SubjectKeyIdentifier.from_public_key(public_key),
            critical=False,
        )

        self.cert = builder.sign(private_key, hashes.SHA256())

    @classmethod
    def from_csr(
        cls,
        csr: x509.CertificateSigningRequest,
        ca_private_key,
        ca_certificate: x509.Certificate,
        subject_data: Optional[dict] = None,
        is_ca_or_int: bool = False,
        path_length: Union[int, None] = None,
        crl_distribution_url: Optional[str] = None,
        serial_number: Optional[int] = None,
    ) -> "X509Issuer":
        if not csr.is_signature_valid:
            raise ValueError("CSR signature is invalid")

        data = dict(subject_data or {})
        if not data.get("X509_COMMON_NAME"):
            for attr in csr.subject:
                if attr.oid == NameOID.COMMON_NAME:
                    data["X509_COMMON_NAME"] = attr.value
                    break
        if not data.get("X509_COMMON_NAME"):
            raise ValueError("CSR has no Common Name and none was provided")

        try:
            san = csr.extensions.get_extension_for_class(x509.SubjectAlternativeName)
            dns_names = san.value.get_values_for_type(x509.DNSName)
            if dns_names:
                data.setdefault("dns_names", list(dns_names))
        except x509.ExtensionNotFound:
            pass

        return cls(
            private_key=ca_private_key,
            public_key=csr.public_key(),
            subject_data=data,
            is_ca_or_int=is_ca_or_int,
            path_length=path_length,
            crl_distribution_url=crl_distribution_url,
            issuer_certificate=ca_certificate,
            serial_number=serial_number,
        )

    @property
    def der(self) -> bytes:
        return self.cert.public_bytes(serialization.Encoding.DER)

    @property
    def pem(self) -> bytes:
        return self.cert.public_bytes(serialization.Encoding.PEM)

    @property
    def x5c(self) -> list[str]:
        return [base64.b64encode(self.der).decode("utf-8")]


def build_crl(
    ca_private_key,
    ca_certificate: x509.Certificate,
    revoked_entries: list[tuple[int, object, Optional[x509.ReasonFlags]]],
) -> x509.CertificateRevocationList:
    """Build a full CRL. Each entry is (serial, revoked_at datetime, optional reason)."""
    builder = (
        x509.CertificateRevocationListBuilder()
        .issuer_name(ca_certificate.subject)
        .last_update(timezone.now())
        .next_update(timezone.now() + timedelta(days=7))
    )
    for serial, revoked_at, reason in revoked_entries:
        revoked = (
            x509.RevokedCertificateBuilder()
            .serial_number(serial)
            .revocation_date(revoked_at)
        )
        if reason is not None:
            revoked = revoked.add_extension(
                x509.CRLReason(reason),
                critical=False,
            )
        builder = builder.add_revoked_certificate(revoked.build())
    return builder.sign(private_key=ca_private_key, algorithm=hashes.SHA256())


def reason_flag_from_code(code: str) -> Optional[x509.ReasonFlags]:
    mapping = {
        "0": x509.ReasonFlags.unspecified,
        "1": x509.ReasonFlags.key_compromise,
        "2": x509.ReasonFlags.ca_compromise,
        "3": x509.ReasonFlags.affiliation_changed,
        "4": x509.ReasonFlags.superseded,
        "5": x509.ReasonFlags.cessation_of_operation,
        "6": x509.ReasonFlags.certificate_hold,
        "8": x509.ReasonFlags.remove_from_crl,
        "9": x509.ReasonFlags.privilege_withdrawn,
        "10": x509.ReasonFlags.aa_compromise,
    }
    return mapping.get(str(code))


def hostname_from_entity_id(entity_id: str) -> str:
    return urlparse(entity_id).hostname or entity_id
