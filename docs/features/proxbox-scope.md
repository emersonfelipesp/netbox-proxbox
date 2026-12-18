# Proxbox Surfaces on Core NetBox Objects

Proxbox adds tabs, buttons, and panels to core NetBox objects such as clusters,
virtual machines, and devices. NetBox can hold objects from more than one
source. A VMware cluster that a different synchronization tool imported is an
example. Proxbox shows its tabs, buttons, and panels only on objects that are
related to Proxbox. Other objects keep the stock NetBox page.

## When an object is related to Proxbox

Proxbox decides from recorded data. A matching name is never sufficient.

A **cluster** is related to Proxbox when one of these records exists:

- a Proxmox cluster tracking record linked to the cluster;
- a Proxmox endpoint that names the cluster as its native cluster;
- a Proxbox cluster sync-state record;
- a Proxmox storage record attached to the cluster.

A **virtual machine** is related to Proxbox when one of these conditions is
true:

- it has a Proxbox virtual-machine sync-state record;
- it has a Proxmox intent record;
- it has a cloud-init record;
- it belongs to a cluster that is related to Proxbox.

The last condition keeps the create workflow available. An operator can create
a virtual machine in NetBox inside a Proxmox cluster and then send it to
Proxmox, before the first synchronization writes a sync-state record.

If Proxbox cannot read the records, it hides the surface.

A **netbox-branching branch** is related when it has an exact Proxbox branch
intent record or the installation has at least one configured Proxmox endpoint.
This keeps the branch intent card off unrelated branch pages on installations
that have not configured Proxmox.

## What is conditional

| Object | Surface | Shown when |
|---|---|---|
| Cluster | Storages tab, Proxmox Summary tab | The cluster is related to Proxbox. |
| Cluster | Sync Now button | A Proxmox cluster tracking record exists. |
| Cluster | Delete Selected action on the Virtual Machines tab | The cluster is related to Proxbox. |
| Virtual machine | Proxmox Config, HA, and Console tabs | The virtual machine is related to Proxbox. |
| Virtual machine | Backups, Snapshots, Task History, and Replications tabs | The virtual machine is related to Proxbox, or records of that type exist for it. |
| Virtual machine | Cloud-init tab | A cloud-init record exists. |
| Virtual machine | Sync Now button | The virtual machine is related to Proxbox. |
| Virtual machine | Set Proxmox intent button | The virtual machine is related to Proxbox and has not been synchronized from Proxmox. |
| Virtual machine, device, cluster, interface, disk | Proxmox panels | The matching sync-state record exists. |
| Device | Sync Now button | The device is linked to a Proxmox node. |
| IP address | Proxbox application services panel | An endpoint service that the user can view is bound to the address. |
| Branch | Proxbox intent card | The branch is related to Proxbox. |

A tab that lists records stays visible while records exist. Recorded backups,
snapshots, task history, and replications therefore stay reachable.

A hidden tab does not change permissions. The page behind each tab keeps its
own permission checks. The virtual-machine Sync Now POST handler repeats the
same relation check and returns HTTP 404 before enqueueing a job for an
unrelated virtual machine.

## Empty values

VM and interface cards display recorded boolean values as translated `Yes` or
`No` labels. They omit the row when synchronization has no value for it.

The Proxmox panels show a row only when the row has a value. An empty row is
not shown. A stored `No` or `0` is a value and is shown. A panel with no values
is not shown.

## Legacy custom fields

Old releases stored synchronized Proxmox values in NetBox custom fields. Typed
sync-state records replaced them, and upgrade migrations removed each custom
field that held no values. A custom field that still held values was kept, so
no data was lost.

Migration `0110` changes each kept Proxbox custom field from "always visible"
to "visible if set". NetBox then shows such a field only on objects where it
has a value. The migration changes a field only when its name and its type both
match a Proxbox definition. It does not change hidden fields, and it does not
change custom fields that an operator created. The reverse migration changes
nothing.

To show a kept field on every object again, edit the custom field in NetBox and
set **UI visible** to **Always**.
