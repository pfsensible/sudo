#!/usr/bin/python
# -*- coding: utf-8 -*-

# Copyright: (c) 2026, Orion Poplawski <orion@nwra.com>
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
---
module: pfsense_sudo_advanced
short_description: Manage pfSense sudo Advanced Settings
version_added: "0.1.0"
description:
  - Control custom configuration for the installed pfSense sudo package.
  - Files in C(/usr/local/etc/sudoers.d) are outside the pfSense configuration backup.
options:
  add_includedir:
    description: Include C(/usr/local/etc/sudoers.d) before or after the permission rows, or disable inclusion with C(none).
    type: str
    required: true
    choices: [none, include_start, include_end]
attributes:
  check_mode:
    description: Predict whether the sudo configuration would change.
    support: full
  diff_mode:
    description: Show the managed settings before and after the task.
    support: full
author: pfsensible contributors (@pfsensible)
"""

EXAMPLES = r"""
- name: Include local sudoers files after the managed entries
  pfsensible.sudo.pfsense_sudo_advanced:
    add_includedir: include_end
"""

RETURN = r"""
commands:
  description: Commands describing the changes to the sudo configuration.
  returned: always
  type: list
  elements: str
"""

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.pfsensible.sudo.plugins.module_utils.sudo import SudoUpdateMixin
from ansible_collections.pfsensible.core.plugins.module_utils.module_config_base import PFSenseModuleConfigBase


SUDO_ADVANCED_ARGUMENT_SPEC = dict(add_includedir=dict(type="str", required=True, choices=["none", "include_start", "include_end"]))


class PFSenseSudoAdvancedModule(SudoUpdateMixin, PFSenseModuleConfigBase):
    """Manage sudo Advanced Settings independently of the permission rows."""

    @staticmethod
    def get_argument_spec():
        return SUDO_ADVANCED_ARGUMENT_SPEC

    def __init__(self, module, pfsense=None):
        super().__init__(module, pfsense, name="pfsense_sudo_advanced", package="sudo", root="sudo", node="config", create_root=True)

    def _params_to_obj(self):
        # Do not round-trip repeated row elements through the settings dict.
        return self._convert_params()

    def _run_post(self):
        for side in ("before", "after"):
            self.diff[side] = {key: value for key, value in self.diff[side].items() if key in self.argument_spec}


def main():
    module = AnsibleModule(argument_spec=SUDO_ADVANCED_ARGUMENT_SPEC, supports_check_mode=True)
    pfmodule = PFSenseSudoAdvancedModule(module)
    pfmodule.run(module.params)
    pfmodule.commit_changes()


if __name__ == "__main__":
    main()
