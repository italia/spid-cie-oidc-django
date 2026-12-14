# X.509 Certificate Authority (Trust Anchor)

The Trust Anchor can act as an **IACA / X.509 CA** for the demo federation. Certificate material is stored in the **database** and managed from Django **Admin**. PEM files on disk are an optional export for consumers such as pyeudiw and the wallet instance demo.

## Enable

1. Ensure `spid_cie_oidc.entity` is in `INSTALLED_APPS`.
2. Configure issuer DN defaults (see `examples/wallet_trust_anchor/.../settingslocal.py.example`):

```python
X509_COUNTRY_NAME = "IT"
X509_STATE_OR_PROVINCE_NAME = "Lazio"
X509_LOCALITY_NAME = "Rome"
X509_ORGANIZATION_NAME = "Example Trust Anchor"
X509_COMMON_NAME = "trust-anchor.example.org"
# Optional: default CDP and export directory
X509_CRL_URL = "http://trust-anchor.example.org:5002/x509/crl.pem"
X509_EXPORT_DIR = "/certs/x509"
```

3. Run migrations: `./manage.py migrate`
4. Create a superuser and open `/admin/`.

## Create the IACA

1. Admin → **X.509 Certificate Authorities** → Add.
2. Set `name` (stable key, e.g. `trust-anchor.example.org`).
3. Paste CA `certificate_pem` and `private_key_pem`, or bootstrap a self-signed IACA in code/shell via `spid_cie_oidc.entity.x509_services.create_self_signed_root_ca`.
4. Set `crl_url` to the public CRL endpoint (see below).
5. Mark `is_active` and `is_root`.

The IACA row in the database is the source of truth. Use the admin action **Export public PEM to X509_EXPORT_DIR** when pyeudiw/wallet need a folder of trusted roots.

## Issue a certificate from a CSR

Generate a CSR (example):

```bash
openssl req -new -newkey ec:<(openssl ecparam -name prime256v1) -nodes \
  -keyout leaf.key -out leaf.csr \
  -subj "/CN=iam-proxy-italia.example.org"
```

Then:

1. Admin → **Issued X.509 Certificates** → **Issue from CSR**.
2. Select the issuing CA, paste or upload the CSR PEM.
3. Optionally override Common Name, Entity ID (SAN URI), extra DNS SANs.
4. Leave **Issue as CA / intermediate** unchecked for a leaf (demo default). Set it only when you need an intermediate CA (`path_length` optional).
5. Submit. The issued certificate is **always saved in the database**. Download PEM from the detail page.

## Browse and revoke

- List/filter issued certificates in Admin (serial, subject, status).
- Detail page shows full PEM and CSR.
- **Revoke** sets status in DB and includes the serial in the next CRL.

## CRL endpoint

- Default active root CA: `GET /x509/crl.pem`
- Named CA: `GET /x509/<ca-name>/crl.pem`
- The response body is a DER-encoded CRL with `Content-Type: application/pkix-crl`. The path stays `crl.pem` so existing CRL distribution points still resolve.

Example:

```bash
curl -sS "http://trust-anchor.example.org:5002/x509/crl.pem"
```

Issued certificates embed this URL in the CRL Distribution Points extension when `crl_url` is set on the CA.

## Use with pyeudiw / wallet

1. Export the IACA PEM into the shared trusted-roots directory (`certificate_authorities_dir` / `trusted_root_certs_dir`).
2. Put the leaf PEM in `leaf_certificate_chains_by_ca` (demo: leaf only; longer chains remain supported).
3. Directory and inline `certificate_authorities` in pyeudiw may be used **together**; inline overrides the same CA key.

## Intermediate CAs

Not required for the demo (IACA signs the leaf directly). Still supported: issue with **Issue as CA / intermediate**, then use that CA to sign further leaves. pyeudiw continues to validate multi-level chains (including path length).
