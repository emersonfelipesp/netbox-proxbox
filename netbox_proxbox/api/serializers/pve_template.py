"""Serializers for cloud image build actions on ProxmoxEndpoint."""

from __future__ import annotations

from rest_framework import serializers


PRODUCT_TYPE_CHOICES = (
    "pve",
    "pbs",
    "pdm",
    "pfsense",
    "opnsense",
    "firecracker",
    "talos",
)
PROVIDER_CHOICES = (
    "debian_cloud_image",
    "ubuntu_cloud_image",
    "proxmox_iso",
    "release_image",
    "source_tree",
)
SOURCE_BUILD_COMMAND_CHOICES = (
    "pfsense_memstickserial",
    "opnsense_dvd",
)


class PVETemplateBuildRequestSerializer(serializers.Serializer):
    """Mirror proxbox-api's ``CloudImageTemplateBuildRequest`` fields."""

    endpoint_id = serializers.IntegerField(required=False, allow_null=True)
    vmid = serializers.IntegerField(required=False, min_value=100)
    name = serializers.RegexField(
        r"^[A-Za-z0-9][A-Za-z0-9._-]*$",
        required=False,
        min_length=1,
        max_length=128,
    )
    target_node = serializers.RegexField(
        r"^[A-Za-z0-9][A-Za-z0-9._-]*$",
        required=False,
        allow_null=True,
        min_length=1,
        max_length=255,
    )
    image_url = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
        write_only=True,
    )
    image_filename = serializers.CharField(
        required=False, allow_null=True, allow_blank=True
    )
    image_storage = serializers.RegexField(
        r"^[A-Za-z0-9][A-Za-z0-9._-]*$",
        required=False,
        min_length=1,
        max_length=64,
    )
    vm_storage = serializers.RegexField(
        r"^[A-Za-z0-9][A-Za-z0-9._-]*$",
        required=False,
        min_length=1,
        max_length=64,
    )
    snippets_storage = serializers.RegexField(
        r"^[A-Za-z0-9][A-Za-z0-9._-]*$",
        required=False,
        min_length=1,
        max_length=64,
    )
    snippets_dir = serializers.CharField(required=False, min_length=1)
    memory_mb = serializers.IntegerField(required=False, min_value=64)
    cores = serializers.IntegerField(required=False, min_value=1)
    disk_size_gb = serializers.IntegerField(
        required=False, allow_null=True, min_value=1
    )
    bridge = serializers.RegexField(
        r"^[A-Za-z][A-Za-z0-9_.:-]*$",
        required=False,
        min_length=1,
        max_length=64,
    )
    ciuser = serializers.CharField(required=False, min_length=1, max_length=64)
    hostname = serializers.CharField(required=False, min_length=1, max_length=128)
    domain = serializers.CharField(required=False, min_length=1, max_length=128)
    node_cidr = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    gateway = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    nameservers = serializers.ListField(
        child=serializers.CharField(allow_blank=True), required=False
    )
    search_domain = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
        max_length=253,
    )
    os_type = serializers.CharField(required=False, min_length=1)
    cpu = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    verify_image_certificates = serializers.BooleanField(required=False)
    description = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
        max_length=8192,
    )
    user_data_yaml = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
        max_length=65536,
        write_only=True,
    )
    first_boot_script = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
        max_length=65536,
        write_only=True,
    )
    product_type = serializers.ChoiceField(choices=PRODUCT_TYPE_CHOICES, required=False)
    product_version = serializers.CharField(
        required=False, allow_null=True, allow_blank=True
    )
    install_qemu_guest_agent = serializers.BooleanField(required=False, allow_null=True)
    install_zabbix_agent2 = serializers.BooleanField(required=False, allow_null=True)
    zabbix_server = serializers.CharField(required=False, min_length=1, max_length=253)
    pve_version_pin = serializers.CharField(
        required=False, allow_null=True, allow_blank=True
    )
    debian_release = serializers.CharField(required=False, allow_blank=True)
    provider = serializers.ChoiceField(
        choices=PROVIDER_CHOICES, required=False, allow_null=True
    )
    checksum_url = serializers.CharField(
        required=False, allow_null=True, allow_blank=True, write_only=True
    )
    sha256 = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    source_tree_path = serializers.CharField(
        required=False, allow_null=True, allow_blank=True, max_length=512
    )
    source_build_command = serializers.ChoiceField(
        choices=SOURCE_BUILD_COMMAND_CHOICES,
        required=False,
        allow_null=True,
    )
    source_artifact_path = serializers.CharField(
        required=False, allow_null=True, allow_blank=True, max_length=512
    )
    execute = serializers.BooleanField(required=False, allow_null=True)
    preflight_plan_token = serializers.CharField(
        required=False,
        allow_null=True,
        min_length=64,
        max_length=4096,
        write_only=True,
    )
    include_sensitive_preview = serializers.BooleanField(required=False)
    ssh_host = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    ssh_user = serializers.CharField(required=False, allow_blank=True)
    ssh_port = serializers.IntegerField(required=False, min_value=1, max_value=65535)
    ssh_identity_file = serializers.CharField(
        required=False, allow_null=True, allow_blank=True
    )
    ssh_known_host_fingerprint = serializers.CharField(
        required=False, allow_null=True, allow_blank=True
    )
    ssh_authorized_keys = serializers.ListField(
        child=serializers.CharField(allow_blank=True), required=False
    )


class PackerFindingSerializer(serializers.Serializer):
    """Mirror proxbox-api's secret-free ``PackerFinding`` model."""

    code = serializers.CharField(min_length=1, max_length=64)
    severity = serializers.ChoiceField(choices=("info", "warning", "error"))
    target = serializers.CharField(min_length=1, max_length=320)
    message = serializers.CharField(min_length=1, max_length=512)


class CloudImageTemplateExecutionSummarySerializer(serializers.Serializer):
    """Mirror proxbox-api's bounded template execution summary."""

    attempted = serializers.BooleanField(required=False)
    enabled = serializers.BooleanField(required=False)
    exit_code = serializers.IntegerField(required=False, allow_null=True)
    stdout_bytes = serializers.IntegerField(required=False, min_value=0)
    stderr_bytes = serializers.IntegerField(required=False, min_value=0)
    stdout_lines = serializers.IntegerField(required=False, min_value=0)
    stderr_lines = serializers.IntegerField(required=False, min_value=0)
    cancellation_attempted = serializers.BooleanField(required=False)
    cancellation_succeeded = serializers.BooleanField(required=False, allow_null=True)


class CloudImageTemplateSensitivePreviewSerializer(serializers.Serializer):
    """Mirror proxbox-api's opt-in sensitive preview response."""

    warning = serializers.ChoiceField(
        choices=(
            "Sensitive preview: may contain credentials, signed URLs, keys, and cloud-init secrets.",
        ),
        required=False,
    )
    image_url = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    source_tree_path = serializers.CharField(
        required=False, allow_null=True, allow_blank=True
    )
    source_artifact_path = serializers.CharField(
        required=False, allow_null=True, allow_blank=True
    )
    generated_userdata = serializers.CharField(
        required=False, allow_null=True, allow_blank=True
    )
    first_boot_script = serializers.CharField(
        required=False, allow_null=True, allow_blank=True
    )
    build_script = serializers.CharField(allow_blank=True)
    commands = serializers.ListField(
        child=serializers.CharField(allow_blank=True), required=False
    )


class PVETemplateBuildResponseSerializer(serializers.Serializer):
    """Mirror proxbox-api's ``CloudImageTemplateBuildResponse`` model."""

    contract_version = serializers.ChoiceField(choices=("2.0",), required=False)
    endpoint_id = serializers.IntegerField(required=False, allow_null=True)
    target_node = serializers.CharField(
        required=False, allow_null=True, allow_blank=True
    )
    vmid = serializers.IntegerField()
    template_vmid = serializers.IntegerField(required=False, allow_null=True)
    name = serializers.CharField(allow_blank=True)
    status = serializers.CharField(allow_blank=True)
    image_volid = serializers.CharField(required=False, allow_blank=True)
    download_upid = serializers.CharField(
        required=False, allow_null=True, allow_blank=True
    )
    create_upid = serializers.CharField(
        required=False, allow_null=True, allow_blank=True
    )
    template_upid = serializers.CharField(
        required=False, allow_null=True, allow_blank=True
    )
    boot = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    scsi0 = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    ide2 = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    pipeline_name = serializers.CharField(required=False, allow_blank=True)
    product_type = serializers.ChoiceField(
        choices=PRODUCT_TYPE_CHOICES, required=False, allow_null=True
    )
    product_version = serializers.CharField(
        required=False, allow_null=True, allow_blank=True
    )
    provider = serializers.ChoiceField(
        choices=PROVIDER_CHOICES, required=False, allow_null=True
    )
    recipe_digest = serializers.CharField(required=False, allow_blank=True)
    operation_id = serializers.CharField(
        required=False, allow_null=True, allow_blank=True
    )
    verified = serializers.BooleanField(required=False)
    recovery_required = serializers.BooleanField(required=False)
    operator_instructions = serializers.CharField(required=False, allow_blank=True)
    execution_enabled = serializers.BooleanField(required=False)
    returncode = serializers.IntegerField(required=False, allow_null=True)
    execution = CloudImageTemplateExecutionSummarySerializer(required=False)
    diagnostics = PackerFindingSerializer(many=True, required=False)
    sensitive_preview = CloudImageTemplateSensitivePreviewSerializer(
        required=False, allow_null=True
    )
