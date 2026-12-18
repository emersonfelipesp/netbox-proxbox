"""Real-NetBox regressions: Proxbox surfaces appear only on related objects.

NetBox renders a tab registered on a core model on every object of that model.
These tests render the real cluster and virtual-machine detail pages for an
object another source owns and for an object Proxbox manages, and require the
plugin's tabs and buttons on the second only. They also evaluate the scope
rule against real rows for every kind of evidence it accepts.
"""

from __future__ import annotations

import os

import pytest

_REQUIRE_DJANGO = os.environ.get("NETBOX_PROXBOX_REQUIRE_DJANGO", "").lower() in (
    "1",
    "true",
    "yes",
)

try:
    import django
except ModuleNotFoundError:
    if _REQUIRE_DJANGO:
        raise
    pytest.skip(
        "Django/NetBox test dependencies are not installed in this environment.",
        allow_module_level=True,
    )

if not hasattr(django, "__path__"):
    pytest.skip(
        "The mocked suite does not provide a real Django package.",
        allow_module_level=True,
    )

os.environ.setdefault("NETBOX_CONFIGURATION", "tests.netbox_test_configuration")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "netbox.settings")

try:
    django.setup()
except Exception as exc:  # pragma: no cover - external test harness availability
    if _REQUIRE_DJANGO:
        raise
    pytest.skip(
        f"NetBox test environment is not available: {exc}",
        allow_module_level=True,
    )

from django.test import Client, TestCase  # noqa: E402
from core.models import Job  # noqa: E402
from virtualization.models import Cluster, ClusterType, VirtualMachine  # noqa: E402

from netbox_proxbox.models import (  # noqa: E402
    ProxboxClusterSyncState,
    ProxboxVirtualMachineSyncState,
    ProxmoxCluster,
    ProxmoxEndpoint,
    ProxmoxStorage,
    ProxmoxVMCloudInit,
    ProxmoxVMIntent,
    VMBackup,
)
from netbox_proxbox.object_scope import (  # noqa: E402
    is_proxbox_cluster,
    is_proxbox_virtual_machine,
    virtual_machine_tab_visible,
)
from tests.django_support import make_user  # noqa: E402

# Path suffixes of every tab the plugin registers on a core model, transcribed
# from the ``register_model_view`` declarations.
CLUSTER_TAB_PATHS = ("storages/", "summary/")
VM_TAB_PATHS = (
    "backups/",
    "snapshots/",
    "task-history/",
    "replications/",
    "proxmox-config/",
    "proxmox-ha/",
    "console/",
)
VM_CLOUDINIT_TAB_PATH = "proxmox-cloudinit/"
VM_SYNC_NOW_PATH = "proxbox-sync-now/"


class ProxboxSurfaceScopeTest(TestCase):
    """Render core detail pages for a foreign and a Proxbox-managed object."""

    @classmethod
    def setUpTestData(cls) -> None:
        cluster_type = ClusterType.objects.create(name="Scope", slug="scope")
        cls.foreign_cluster = Cluster.objects.create(
            name="scope-vmware-cluster", type=cluster_type
        )
        cls.foreign_vm = VirtualMachine.objects.create(
            name="scope-vmware-guest", cluster=cls.foreign_cluster
        )
        cls.proxbox_cluster = Cluster.objects.create(
            name="scope-proxmox-cluster", type=cluster_type
        )
        cls.endpoint = ProxmoxEndpoint.objects.create(
            name="scope-endpoint", domain="scope.example.test", enabled=True
        )
        # ``bulk_create`` writes the tracking link directly, as the protected
        # cluster binding action would after it verified ownership.
        ProxmoxCluster.objects.bulk_create(
            [
                ProxmoxCluster(
                    endpoint=cls.endpoint,
                    netbox_cluster=cls.proxbox_cluster,
                    name="scope-proxmox-cluster",
                )
            ]
        )
        cls.proxbox_vm = VirtualMachine.objects.create(
            name="scope-proxmox-guest", cluster=cls.proxbox_cluster
        )
        ProxboxVirtualMachineSyncState.objects.create(
            virtual_machine=cls.proxbox_vm,
            proxmox_vm_id=101,
            proxmox_start_at_boot=True,
            proxmox_qemu_agent=False,
        )
        cls.clusterless_vm = VirtualMachine.objects.create(name="scope-clusterless")

    def setUp(self) -> None:
        self.user = make_user(
            username=f"scope-{self._testMethodName}"[:150],
            email="scope@example.invalid",
            password="test-password",
            is_staff=True,
            is_superuser=True,
        )
        self.client = Client()
        self.client.force_login(self.user)

    def _page(self, obj: object) -> str:
        response = self.client.get(obj.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_foreign_cluster_page_shows_no_proxbox_tab(self) -> None:
        page = self._page(self.foreign_cluster)
        base = self.foreign_cluster.get_absolute_url()

        for path in CLUSTER_TAB_PATHS:
            self.assertNotIn(f'href="{base}{path}"', page, path)
        self.assertNotIn("Proxmox Summary", page)

    def test_proxbox_cluster_page_shows_every_proxbox_tab(self) -> None:
        page = self._page(self.proxbox_cluster)
        base = self.proxbox_cluster.get_absolute_url()

        for path in CLUSTER_TAB_PATHS:
            self.assertIn(f'href="{base}{path}"', page, path)

    def test_foreign_virtual_machine_page_shows_no_proxbox_surface(self) -> None:
        page = self._page(self.foreign_vm)
        base = self.foreign_vm.get_absolute_url()

        for path in (*VM_TAB_PATHS, VM_CLOUDINIT_TAB_PATH):
            self.assertNotIn(f'href="{base}{path}"', page, path)
        self.assertNotIn(f"{base}{VM_SYNC_NOW_PATH}", page)
        self.assertNotIn("Set Proxmox intent", page)
        self.assertNotIn("Proxmox Config", page)

    def test_clusterless_virtual_machine_has_no_button_and_post_is_refused(
        self,
    ) -> None:
        page = self._page(self.clusterless_vm)
        base = self.clusterless_vm.get_absolute_url()
        jobs_before = Job.objects.count()

        self.assertNotIn("Set Proxmox intent", page)
        self.assertNotIn(f"{base}{VM_SYNC_NOW_PATH}", page)
        response = self.client.post(f"{base}{VM_SYNC_NOW_PATH}")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(Job.objects.count(), jobs_before)

    def test_proxbox_virtual_machine_page_shows_every_proxbox_tab(self) -> None:
        page = self._page(self.proxbox_vm)
        base = self.proxbox_vm.get_absolute_url()

        for path in VM_TAB_PATHS:
            self.assertIn(f'href="{base}{path}"', page, path)
        self.assertIn(f"{base}{VM_SYNC_NOW_PATH}", page)
        # Cloud-init additionally needs its own record.
        self.assertNotIn(f'href="{base}{VM_CLOUDINIT_TAB_PATH}"', page)

    def test_cloud_init_tab_appears_with_its_record(self) -> None:
        ProxmoxVMCloudInit.objects.create(virtual_machine=self.proxbox_vm)

        page = self._page(self.proxbox_vm)

        self.assertIn(
            f'href="{self.proxbox_vm.get_absolute_url()}{VM_CLOUDINIT_TAB_PATH}"',
            page,
        )

    def test_unsynchronized_guest_of_a_proxbox_cluster_offers_the_create_workflow(
        self,
    ) -> None:
        vm = VirtualMachine.objects.create(
            name="scope-new-guest", cluster=self.proxbox_cluster
        )

        page = self._page(vm)

        self.assertIn("Set Proxmox intent", page)
        self.assertIn(f'href="{vm.get_absolute_url()}proxmox-config/"', page)

    def test_card_omits_rows_without_a_value(self) -> None:
        page = self._page(self.proxbox_vm)

        self.assertIn("Proxmox VM ID", page)
        self.assertIn("101", page)
        self.assertRegex(page, r"Start at boot</th>\s*<td>\s*Yes\s*</td>")
        self.assertRegex(page, r"QEMU guest agent</th>\s*<td>\s*No\s*</td>")
        # Nothing recorded these, so their rows are not rendered at all.
        for label in ("Search domain", "TCP states", "Storage IDs", "CPU type"):
            self.assertNotIn(label, page, label)

    def test_cluster_summary_uses_only_the_recorded_endpoint_relation(self) -> None:
        matching_name = ProxmoxEndpoint.objects.create(
            name=self.proxbox_cluster.name,
            domain="wrong.example.test",
            enabled=True,
        )
        ProxmoxEndpoint.objects.filter(pk=self.endpoint.pk).update(
            netbox_cluster=self.proxbox_cluster
        )

        response = self.client.get(f"{self.proxbox_cluster.get_absolute_url()}summary/")
        page = response.content.decode()

        self.assertEqual(response.status_code, 200)
        # The other endpoint has the same name as the cluster, so its name is
        # always on the page. Its link is there only if the view selected it.
        self.assertIn(f'href="{self.endpoint.get_absolute_url()}"', page)
        self.assertNotIn(f'href="{matching_name.get_absolute_url()}"', page)
        self.assertNotIn("Storage Count", page)


class ProxboxScopeEvidenceTest(TestCase):
    """Evaluate the scope rule against real rows, one evidence source each."""

    def setUp(self) -> None:
        self.cluster_type = ClusterType.objects.create(name="Evidence", slug="evidence")
        self.cluster = Cluster.objects.create(
            name="evidence-cluster", type=self.cluster_type
        )
        self.vm = VirtualMachine.objects.create(
            name="evidence-guest", cluster=self.cluster
        )
        self.endpoint = ProxmoxEndpoint.objects.create(
            name="evidence-endpoint", domain="evidence.example.test", enabled=True
        )

    def _fresh_cluster(self) -> Cluster:
        return Cluster.objects.get(pk=self.cluster.pk)

    def _fresh_vm(self) -> VirtualMachine:
        return VirtualMachine.objects.get(pk=self.vm.pk)

    def test_objects_without_evidence_are_unrelated(self) -> None:
        self.assertFalse(is_proxbox_cluster(self._fresh_cluster()))
        self.assertFalse(is_proxbox_virtual_machine(self._fresh_vm()))

    def test_a_matching_name_is_not_evidence(self) -> None:
        other = Cluster.objects.create(name="tracked", type=self.cluster_type)
        ProxmoxCluster.objects.bulk_create(
            [
                ProxmoxCluster(
                    endpoint=self.endpoint,
                    netbox_cluster=other,
                    name="evidence-cluster",
                )
            ]
        )

        self.assertFalse(is_proxbox_cluster(self._fresh_cluster()))

    def test_tracking_row_marks_the_cluster(self) -> None:
        ProxmoxCluster.objects.bulk_create(
            [
                ProxmoxCluster(
                    endpoint=self.endpoint, netbox_cluster=self.cluster, name="pve"
                )
            ]
        )

        self.assertTrue(is_proxbox_cluster(self._fresh_cluster()))
        self.assertTrue(is_proxbox_virtual_machine(self._fresh_vm()))

    def test_endpoint_binding_marks_the_cluster(self) -> None:
        ProxmoxEndpoint.objects.filter(pk=self.endpoint.pk).update(
            netbox_cluster=self.cluster
        )

        self.assertTrue(is_proxbox_cluster(self._fresh_cluster()))

    def test_cluster_sidecar_marks_the_cluster(self) -> None:
        ProxboxClusterSyncState.objects.bulk_create(
            [ProxboxClusterSyncState(cluster=self.cluster)]
        )

        self.assertTrue(is_proxbox_cluster(self._fresh_cluster()))

    def test_storage_row_marks_the_cluster(self) -> None:
        ProxmoxStorage.objects.create(cluster=self.cluster, name="local-lvm")

        self.assertTrue(is_proxbox_cluster(self._fresh_cluster()))

    def test_virtual_machine_sidecar_marks_the_guest(self) -> None:
        ProxboxVirtualMachineSyncState.objects.create(virtual_machine=self.vm)

        self.assertTrue(is_proxbox_virtual_machine(self._fresh_vm()))

    def test_intent_marks_the_guest(self) -> None:
        ProxmoxVMIntent.objects.create(virtual_machine=self.vm)

        self.assertTrue(is_proxbox_virtual_machine(self._fresh_vm()))

    def test_cloud_init_record_marks_the_guest(self) -> None:
        ProxmoxVMCloudInit.objects.create(virtual_machine=self.vm)

        self.assertTrue(is_proxbox_virtual_machine(self._fresh_vm()))

    def test_recorded_child_rows_keep_their_own_tab_visible(self) -> None:
        visible = virtual_machine_tab_visible(
            lambda obj: VMBackup.objects.filter(virtual_machine=obj)
        )
        self.assertFalse(visible(self._fresh_vm()))

        VMBackup.objects.create(virtual_machine=self.vm, volume_id="store:backup/1")

        # The backup is evidence for the Backups tab only.
        self.assertTrue(visible(self._fresh_vm()))
        self.assertFalse(is_proxbox_virtual_machine(self._fresh_vm()))

    def test_the_rule_is_evaluated_once_per_instance(self) -> None:
        vm = self._fresh_vm()
        with self.assertNumQueries(7):
            self.assertFalse(is_proxbox_virtual_machine(vm))
        with self.assertNumQueries(0):
            for _ in range(10):
                self.assertFalse(is_proxbox_virtual_machine(vm))
