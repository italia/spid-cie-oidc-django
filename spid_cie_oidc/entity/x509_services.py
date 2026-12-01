"""Helpers to issue, revoke, export and build CRLs from DB-backed X.509 material."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from datetime import timedelta

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from django.utils import timezone

from spid_cie_oidc.entity.models import IssuedX509Certificate, X509CertificateAuthority
from spid_cie_oidc.entity.x509 import (
    X509Issuer,
    _key_usage,
    _san_from_data,
    _subject_name_from_data,
    build_crl,
    hostname_from_entity_id,
    load_pem_csr,
    load_pem_private_key,
    reason_flag_from_code,
)

logger = logging.getLogger(__name__)


def issue_certificate_from_csr(
    ca: X509CertificateAuthority,
    csr_pem: str,
    *,
    common_name: Optional[str] = None,
    entity_id: Optional[str] = None,
    dns_names: Optional[list[str]] = None,
    is_ca_or_int: bool = False,
    path_length: Optional[int] = None,
    descendant_sub: str = "",
    notes: str = "",
) -> IssuedX509Certificate:
    csr = load_pem_csr(csr_pem)
    subject_data: dict = {}
    if common_name:
        subject_data["X509_COMMON_NAME"] = common_name
    if entity_id:
        subject_data["entity_id"] = entity_id
        subject_data.setdefault(
            "X509_COMMON_NAME",
            hostname_from_entity_id(entity_id),
        )
    if dns_names:
        subject_data["dns_names"] = dns_names

    issuer = X509Issuer.from_csr(
        csr=csr,
        ca_private_key=ca.cryptography_private_key,
        ca_certificate=ca.cryptography_certificate,
        subject_data=subject_data,
        is_ca_or_int=is_ca_or_int,
        path_length=path_length,
        crl_distribution_url=ca.crl_url or None,
    )
    cert = issuer.cert
    san_text = ""
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName)
        san_text = ", ".join(str(n) for n in san.value)
    except x509.ExtensionNotFound:
        pass

    return IssuedX509Certificate.objects.create(
        ca=ca,
        serial_number=format(cert.serial_number, "x"),
        subject=cert.subject.rfc4514_string(),
        san=san_text,
        certificate_pem=issuer.pem.decode("utf-8"),
        csr_pem=csr_pem.strip(),
        not_valid_before=cert.not_valid_before_utc,
        not_valid_after=cert.not_valid_after_utc,
        status=IssuedX509Certificate.STATUS_VALID,
        is_ca=is_ca_or_int,
        path_length=path_length,
        descendant_sub=descendant_sub or "",
        notes=notes or "",
    )


def revoke_certificate(
    issued: IssuedX509Certificate,
    reason_code: str = "0",
) -> IssuedX509Certificate:
    issued.status = IssuedX509Certificate.STATUS_REVOKED
    issued.revocation_motivation = reason_code
    issued.revoked_at = timezone.now()
    issued.save(
        update_fields=[
            "status",
            "revocation_motivation",
            "revoked_at",
            "modified",
        ]
    )
    return issued


def build_ca_crl_pem(ca: X509CertificateAuthority) -> bytes:
    revoked = IssuedX509Certificate.objects.filter(
        ca=ca,
        status=IssuedX509Certificate.STATUS_REVOKED,
        revoked_at__isnull=False,
    )
    entries = [
        (
            int(item.serial_number, 16),
            item.revoked_at,
            reason_flag_from_code(item.revocation_motivation or "0"),
        )
        for item in revoked
    ]
    crl = build_crl(
        ca.cryptography_private_key,
        ca.cryptography_certificate,
        entries,
    )
    return crl.public_bytes(serialization.Encoding.PEM)


def export_ca_pem(ca: X509CertificateAuthority, directory: str) -> Path:
    """Write the CA public PEM into directory/<name>.pem (derived artifact)."""
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(c if c.isalnum() or c in ".-_" else "_" for c in ca.name)
    out = path / f"{safe_name}.pem"
    out.write_text(ca.certificate_pem.strip() + "\n", encoding="utf-8")
    logger.info("Exported CA %s to %s", ca.name, out)
    return out


def create_self_signed_root_ca(
    *,
    name: str,
    common_name: str,
    private_key_pem: str,
    crl_url: str = "",
    entity_id: str = "",
    notes: str = "",
) -> X509CertificateAuthority:
    """Bootstrap a self-signed IACA from a private key PEM and persist it in DB."""
    key = load_pem_private_key(private_key_pem)
    subject_data = {
        "X509_COMMON_NAME": common_name,
        "entity_id": entity_id or f"https://{common_name}",
    }
    subject, cn = _subject_name_from_data(subject_data)
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(timezone.now() - timedelta(minutes=5))
        .not_valid_after(timezone.now() + timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(_key_usage(True), critical=True)
        .add_extension(_san_from_data(cn, subject_data), critical=False)
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(key.public_key()),
            critical=False,
        )
    )
    if crl_url:
        builder = builder.add_extension(
            x509.CRLDistributionPoints(
                [
                    x509.DistributionPoint(
                        full_name=[x509.UniformResourceIdentifier(crl_url)],
                        relative_name=None,
                        reasons=None,
                        crl_issuer=None,
                    )
                ]
            ),
            critical=False,
        )
    cert = builder.sign(key, hashes.SHA256())
    pem = cert.public_bytes(serialization.Encoding.PEM).decode("utf-8")
    return X509CertificateAuthority.objects.create(
        name=name,
        certificate_pem=pem,
        private_key_pem=private_key_pem.strip(),
        crl_url=crl_url,
        is_active=True,
        is_root=True,
        notes=notes,
    )
