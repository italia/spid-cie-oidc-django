from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("spid_cie_oidc_entity", "0033_alter_federationentityconfiguration_entity_type"),
    ]

    operations = [
        migrations.CreateModel(
            name="X509CertificateAuthority",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created", models.DateTimeField(auto_now_add=True)),
                ("modified", models.DateTimeField(auto_now=True)),
                ("name", models.CharField(help_text="Stable key / DNS name used as certificate_authorities map key", max_length=255, unique=True)),
                ("certificate_pem", models.TextField(help_text="CA certificate PEM (public)")),
                ("private_key_pem", models.TextField(help_text="CA private key PEM")),
                ("crl_url", models.URLField(blank=True, default="", help_text="CRL Distribution Point URL embedded in issued certificates", max_length=512)),
                ("is_active", models.BooleanField(default=True)),
                ("is_root", models.BooleanField(default=True, help_text="True for IACA/root; False for an intermediate CA")),
                ("notes", models.TextField(blank=True, default="")),
            ],
            options={
                "verbose_name": "X.509 Certificate Authority",
                "verbose_name_plural": "X.509 Certificate Authorities",
            },
        ),
        migrations.CreateModel(
            name="IssuedX509Certificate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created", models.DateTimeField(auto_now_add=True)),
                ("modified", models.DateTimeField(auto_now=True)),
                ("serial_number", models.CharField(db_index=True, max_length=64)),
                ("subject", models.CharField(max_length=512)),
                ("san", models.TextField(blank=True, default="", help_text="Subject Alternative Names")),
                ("certificate_pem", models.TextField(help_text="Issued certificate PEM")),
                ("csr_pem", models.TextField(blank=True, default="", help_text="Original CSR PEM")),
                ("not_valid_before", models.DateTimeField()),
                ("not_valid_after", models.DateTimeField()),
                ("status", models.CharField(choices=[("valid", "valid"), ("revoked", "revoked")], default="valid", max_length=16)),
                ("revocation_motivation", models.CharField(blank=True, choices=[("0", "unspecified"), ("1", "keyCompromise"), ("2", "cACompromise"), ("3", "affiliationChanged"), ("4", "superseded"), ("5", "cessationOfOperation"), ("6", "certificateHold"), ("8", "removeFromCRL"), ("9", "privilegeWithdrawn"), ("10", "aACompromise")], default="", max_length=33)),
                ("revoked_at", models.DateTimeField(blank=True, null=True)),
                ("is_ca", models.BooleanField(default=False, help_text="True if this certificate is itself a CA (intermediate)")),
                ("path_length", models.PositiveIntegerField(blank=True, null=True)),
                ("descendant_sub", models.URLField(blank=True, default="", help_text="Optional Federation descendant subject URL linked to this certificate", max_length=255)),
                ("notes", models.TextField(blank=True, default="")),
                ("ca", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="issued_certificates", to="spid_cie_oidc_entity.x509certificateauthority")),
            ],
            options={
                "verbose_name": "Issued X.509 Certificate",
                "verbose_name_plural": "Issued X.509 Certificates",
                "unique_together": {("ca", "serial_number")},
            },
        ),
    ]
