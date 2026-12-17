# Installing the Plugin Using Git

This is the recommended installation path for the current repository state.

## Why This Is Recommended

The active source requires NetBox 4.7.0 through 4.7.99 and Python 3.14 or later.

## Install

```bash
cd /opt/netbox/netbox
git clone https://github.com/emersonfelipesp/netbox-proxbox.git

source /opt/netbox/venv/bin/activate
pip install -e /opt/netbox/netbox/netbox-proxbox

cd /opt/netbox/netbox
python3 manage.py migrate netbox_proxbox
python3 manage.py collectstatic --no-input
sudo systemctl restart netbox
```

## Enable The Plugin

Add the plugin to `/opt/netbox/netbox/netbox/configuration.py`:

```python
PLUGINS = ["netbox_proxbox"]
```

## Notes

- The plugin declares `min_version = "4.7.0"` and `max_version = "4.7.99"`,
  both sourced from `netbox_proxbox/compat.py`. NetBox `4.7.0` - `4.7.99` is
  the backward-compatible **stable** tier, including official v4.7.0 GA.
  Silence it with `PLUGINS_CONFIG = {"netbox_proxbox": {"silence_netbox_compatibility_warning": True}}` — NetBox does not read `SILENCED_SYSTEM_CHECKS` from `configuration.py`.
- Proxbox uses NetBox's JobRunner queue APIs and runs on the default RQ queue (`RQ_QUEUE_DEFAULT`).
- The project requires Python `>=3.14`.
- `pip install -e` is useful while the repository is moving faster than packaged releases.

## Next Step

After the plugin is installed in NetBox, continue with [Backend Setup](./backend-setup.md).
