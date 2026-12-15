# Copyright: (c) 2026, pfsensible contributors
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type


import os


SUDOERS_PATH = "/usr/local/etc/sudoers"
SUDO_UPDATE_PHP = """
require_once("/usr/local/pkg/sudo.inc");
sudo_write_config();
"""


def sudoers_revision():
    """Track both atomic replacement and PHP's cross-filesystem copy from /tmp."""
    try:
        info = os.stat(SUDOERS_PATH)
    except FileNotFoundError:
        return None
    return info.st_ino, info.st_mtime_ns, info.st_size


class SudoUpdateMixin:
    """Apply saved pfSense sudo settings."""

    def _update(self):
        # The package logs visudo errors without returning a failure status.
        has_rows = self.pfsense.root.find("installedpackages/sudo/config/row") is not None
        try:
            previous = sudoers_revision()
            rc, stdout, stderr = self.pfsense.phpshell(SUDO_UPDATE_PHP, debug=False)
            current = sudoers_revision()
        except OSError as error:
            self.module.fail_json(msg=f"Saved the configuration but could not check sudoers: {error}", changed=True)

        if rc or (has_rows and current is None) or (not has_rows and current is not None):
            self.module.fail_json(
                msg="Saved the configuration but failed to apply sudoers. Check the pfSense system log.",
                changed=True,
                rc=rc,
                stdout=stdout,
                stderr=stderr,
            )
        if has_rows and current == previous:
            self.module.fail_json(
                msg="Saved the configuration but sudoers was not rewritten. Check the pfSense system log for visudo errors.",
                changed=True,
                stdout=stdout,
                stderr=stderr,
            )
        return rc, stdout, stderr
