import logging

from django import forms
from django.contrib import admin, messages
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import path, reverse  # path used in get_urls
from django.utils.translation import gettext_lazy as _

from spid_cie_oidc.entity.models import (
    FederationHistoricalKey,
    IssuedX509Certificate,
    X509CertificateAuthority,
)
from spid_cie_oidc.entity.x509_services import (
    export_ca_pem,
    issue_certificate_from_csr,
    revoke_certificate,
)

logger = logging.getLogger(__name__)


class IssueFromCSRForm(forms.Form):
    ca = forms.ModelChoiceField(
        queryset=X509CertificateAuthority.objects.filter(is_active=True),
        label=_("Issuing CA"),
    )
    csr_pem = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 12, "cols": 80}),
        label=_("CSR (PEM)"),
        help_text=_("Paste a PEM-encoded Certificate Signing Request"),
    )
    csr_file = forms.FileField(
        required=False,
        label=_("CSR file (optional)"),
        help_text=_("If set, replaces the textarea content"),
    )
    common_name = forms.CharField(
        required=False,
        label=_("Common Name override"),
    )
    entity_id = forms.URLField(
        required=False,
        label=_("Entity ID (SAN URI)"),
    )
    dns_names = forms.CharField(
        required=False,
        label=_("Extra DNS SANs"),
        help_text=_("Comma-separated DNS names"),
    )
    is_ca_or_int = forms.BooleanField(
        required=False,
        initial=False,
        label=_("Issue as CA / intermediate"),
    )
    path_length = forms.IntegerField(
        required=False,
        min_value=0,
        label=_("Path length (CA only)"),
    )
    descendant_sub = forms.URLField(
        required=False,
        label=_("Federation descendant sub"),
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        label=_("Notes"),
    )


class RevokeCertificateForm(forms.Form):
    reason = forms.ChoiceField(
        choices=FederationHistoricalKey.REVOCATION_REASONS_MAP,
        initial="0",
        label=_("Revocation reason"),
    )


@admin.register(X509CertificateAuthority)
class X509CertificateAuthorityAdmin(admin.ModelAdmin):
    list_display = ("name", "is_root", "is_active", "crl_url", "created", "modified")
    list_filter = ("is_root", "is_active", "created")
    search_fields = ("name", "certificate_pem", "notes")
    readonly_fields = ("created", "modified")
    actions = ["export_pem_action"]

    @admin.action(description=_("Export public PEM to X509_EXPORT_DIR"))
    def export_pem_action(self, request, queryset):
        from django.conf import settings

        export_dir = getattr(settings, "X509_EXPORT_DIR", None)
        if not export_dir:
            self.message_user(
                request,
                _("Set X509_EXPORT_DIR in settings to export PEM files."),
                level=messages.ERROR,
            )
            return
        for ca in queryset:
            path = export_ca_pem(ca, export_dir)
            self.message_user(request, _("Exported %(name)s to %(path)s") % {
                "name": ca.name,
                "path": path,
            })


@admin.register(IssuedX509Certificate)
class IssuedX509CertificateAdmin(admin.ModelAdmin):
    list_display = (
        "subject",
        "serial_number",
        "ca",
        "status",
        "is_ca",
        "not_valid_after",
        "created",
    )
    list_filter = ("status", "is_ca", "ca", "created")
    search_fields = ("subject", "serial_number", "san", "descendant_sub", "notes")
    readonly_fields = (
        "ca",
        "serial_number",
        "subject",
        "san",
        "certificate_pem",
        "csr_pem",
        "not_valid_before",
        "not_valid_after",
        "status",
        "revocation_motivation",
        "revoked_at",
        "is_ca",
        "path_length",
        "descendant_sub",
        "created",
        "modified",
    )
    actions = ["revoke_selected"]
    change_list_template = "admin/entity/issuedx509certificate/change_list.html"
    change_form_template = "admin/entity/issuedx509certificate/change_form.html"

    def has_add_permission(self, request):
        return False

    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path(
                "issue-from-csr/",
                self.admin_site.admin_view(self.issue_from_csr_view),
                name="entity_issuedx509certificate_issue_from_csr",
            ),
            path(
                "<path:object_id>/revoke/",
                self.admin_site.admin_view(self.revoke_view),
                name="entity_issuedx509certificate_revoke",
            ),
            path(
                "<path:object_id>/download/",
                self.admin_site.admin_view(self.download_pem_view),
                name="entity_issuedx509certificate_download",
            ),
        ]
        return custom + urls

    def issue_from_csr_view(self, request):
        if request.method == "POST":
            form = IssueFromCSRForm(request.POST, request.FILES)
            if form.is_valid():
                csr_pem = form.cleaned_data["csr_pem"]
                upload = form.cleaned_data.get("csr_file")
                if upload:
                    csr_pem = upload.read().decode("utf-8")
                dns_raw = form.cleaned_data.get("dns_names") or ""
                dns_names = [d.strip() for d in dns_raw.split(",") if d.strip()]
                try:
                    issued = issue_certificate_from_csr(
                        form.cleaned_data["ca"],
                        csr_pem,
                        common_name=form.cleaned_data.get("common_name") or None,
                        entity_id=form.cleaned_data.get("entity_id") or None,
                        dns_names=dns_names or None,
                        is_ca_or_int=form.cleaned_data.get("is_ca_or_int") or False,
                        path_length=form.cleaned_data.get("path_length"),
                        descendant_sub=form.cleaned_data.get("descendant_sub") or "",
                        notes=form.cleaned_data.get("notes") or "",
                    )
                except Exception as exc:
                    logger.exception("CSR issuance failed")
                    messages.error(request, str(exc))
                else:
                    messages.success(
                        request,
                        _("Issued certificate %(serial)s for %(subject)s")
                        % {"serial": issued.serial_number, "subject": issued.subject},
                    )
                    return HttpResponseRedirect(
                        reverse(
                            "admin:entity_issuedx509certificate_change",
                            args=[issued.pk],
                        )
                    )
        else:
            form = IssueFromCSRForm()

        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "form": form,
            "title": _("Issue X.509 certificate from CSR"),
        }
        return render(request, "admin/entity/issue_from_csr.html", context)

    def revoke_view(self, request, object_id):
        issued = get_object_or_404(IssuedX509Certificate, pk=object_id)
        if issued.status == IssuedX509Certificate.STATUS_REVOKED:
            messages.warning(request, _("Certificate is already revoked."))
            return HttpResponseRedirect(
                reverse("admin:entity_issuedx509certificate_change", args=[issued.pk])
            )
        if request.method == "POST":
            form = RevokeCertificateForm(request.POST)
            if form.is_valid():
                revoke_certificate(issued, form.cleaned_data["reason"])
                messages.success(request, _("Certificate revoked."))
                return HttpResponseRedirect(
                    reverse(
                        "admin:entity_issuedx509certificate_change",
                        args=[issued.pk],
                    )
                )
        else:
            form = RevokeCertificateForm()
        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "form": form,
            "original": issued,
            "title": _("Revoke certificate"),
        }
        return render(request, "admin/entity/revoke_certificate.html", context)

    def download_pem_view(self, request, object_id):
        issued = get_object_or_404(IssuedX509Certificate, pk=object_id)
        response = HttpResponse(
            issued.certificate_pem,
            content_type="application/x-pem-file",
        )
        response["Content-Disposition"] = (
            f'attachment; filename="{issued.serial_number}.pem"'
        )
        return response

    @admin.action(description=_("Revoke selected certificates"))
    def revoke_selected(self, request, queryset):
        count = 0
        for issued in queryset.filter(status=IssuedX509Certificate.STATUS_VALID):
            revoke_certificate(issued, "0")
            count += 1
        self.message_user(request, _("Revoked %(count)s certificate(s).") % {"count": count})
