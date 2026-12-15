#!/usr/bin/python
# -*- coding: utf-8 -*-

# Copyright: (c) 2026, Orion Poplawski <orion@nwra.com>
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
---
module: pfsense_sudo_entry
short_description: Manage pfSense sudo permission entries
version_added: "0.1.0"
description:
  - Manage permission rows in the installed pfSense sudo package.
  - By default all four fields must be supplied and matched. Creation always requires all four fields.
  - Use C(keys) to update only supplied fields on an existing row.
options:
  username:
    description: Account receiving permission, in C(user:name) or C(group:name) format.
    type: str
  runas:
    description: Target account in C(user:name) or C(group:name) format, or C(user:ALL) for any user.
    type: str
  nopasswd:
    description: Allow execution without a password. A missing checkbox matches false.
    type: bool
  cmdlist:
    description: Comma-separated absolute command paths with optional arguments, or C(ALL). Existing blank lists match C(ALL).
    type: str
  keys:
    description:
      - Nonempty list of distinct fields identifying a row. Supply a value for each listed field.
      - Only these fields select entries for removal.
    type: list
    elements: str
    choices: [username, runas, nopasswd, cmdlist]
  state:
    description:
      - C(present) creates an entry, updates a single match or fails on multiple matches.
      - C(absent) removes every match. Removing the last row causes the package to remove sudoers.
    type: str
    default: present
    choices: [present, absent]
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
- name: Allow operators to view interface information
  pfsensible.sudo.pfsense_sudo_entry:
    username: group:operators
    runas: user:root
    nopasswd: false
    cmdlist: /sbin/ifconfig -a

- name: Change the password requirement on an existing entry
  pfsensible.sudo.pfsense_sudo_entry:
    keys: [username, runas, cmdlist]
    username: group:operators
    runas: user:root
    cmdlist: /sbin/ifconfig -a
    nopasswd: true

- name: Remove all entries for operators
  pfsensible.sudo.pfsense_sudo_entry:
    keys: [username]
    username: group:operators
    state: absent
"""

RETURN = r"""
commands:
  description: Commands describing the changes to the sudo configuration.
  returned: always
  type: list
  elements: str
"""

import re

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.pfsensible.sudo.plugins.module_utils.sudo import SudoUpdateMixin
from ansible_collections.pfsensible.core.plugins.module_utils.module_base import PFSenseModuleBase


SUDO_ENTRY_FIELDS = ("username", "runas", "nopasswd", "cmdlist")
SUDO_ENTRY_ARGUMENT_SPEC = dict(
    username=dict(type="str"),
    runas=dict(type="str"),
    nopasswd=dict(type="bool"),
    cmdlist=dict(type="str"),
    keys=dict(type="list", elements="str", choices=list(SUDO_ENTRY_FIELDS)),
    state=dict(type="str", choices=["present", "absent"], default="present"),
)


class PFSenseSudoEntryModule(SudoUpdateMixin, PFSenseModuleBase):
    """Manage pfSense sudo entries."""

    @staticmethod
    def get_argument_spec():
        return SUDO_ENTRY_ARGUMENT_SPEC

    def __init__(self, module, pfsense=None):
        super().__init__(
            module,
            pfsense,
            name="pfsense_sudo_entry",
            package="sudo",
            root="sudo/config",
            node="row",
            key=None,
            create_root=True,
            bool_values={"nopasswd": (None, "ON")},
            non_xml_params=("keys",),
        )
        self.match_fields = SUDO_ENTRY_FIELDS

    def _validate_params(self):
        keys = self.params["keys"]
        if keys is not None and (not keys or len(keys) != len(set(keys))):
            self.module.fail_json(msg="keys must be a nonempty list of distinct sudo fields")
        self.match_fields = keys if keys is not None else SUDO_ENTRY_FIELDS

        missing = [field for field in self.match_fields if self.params[field] is None]
        if missing:
            self.module.fail_json(msg="Missing sudo fields required for matching: " + ", ".join(missing))

        if self.params["state"] == "absent":
            return

        for field in ("username", "runas"):
            value = self.params[field]
            if value is None or (field == "runas" and value == "user:ALL"):
                continue
            if not re.fullmatch(r"(user|group):[a-zA-Z0-9_.-]+[$]?", value) or value.endswith(":ALL"):
                self.module.fail_json(msg=f"{field} must specify user:name or group:name")

        commands = self.params["cmdlist"]
        if commands is not None and commands != "ALL":
            if any(ch in commands for ch in "\r\n\x00") or not all(cmd.strip().startswith("/") for cmd in commands.split(",")):
                self.module.fail_json(msg="cmdlist must be ALL or a single-line, comma-separated list of absolute command paths")

    def _params_to_obj(self, obj=None):
        return self._convert_params(obj)

    def _matching_entries(self):
        for item in self.root_elt.findall(self.node):
            entry = self.pfsense.element_to_dict(item)
            if entry.get("nopasswd") != "ON":
                entry.pop("nopasswd", None)
            if entry.get("cmdlist") in (None, "", "all"):
                entry["cmdlist"] = "ALL"
            if all(entry.get(field) == self.obj.get(field) for field in self.match_fields):
                yield item

    def _find_target(self):
        # Removal uses every match, while an update needs a unique target.
        if self.params["state"] == "absent":
            return None
        matches = list(self._matching_entries())
        if len(matches) > 1:
            self.module.fail_json(msg=f"Found {len(matches)} sudo entries matching " + ", ".join(self.match_fields))
        if not matches:
            return None
        # Preserve the package's equivalent spellings on an existing row.
        target = matches[0]
        if self.obj.get("cmdlist") == "ALL" and target.findtext("cmdlist") in (None, "", "all"):
            del self.obj["cmdlist"]
        return target

    def _create_target(self):
        missing = [field for field in SUDO_ENTRY_FIELDS if self.params[field] is None]
        if missing:
            self.module.fail_json(msg="Missing sudo fields required for creation: " + ", ".join(missing))
        return super()._create_target()

    def _remove(self):
        before = []
        for item in self._matching_entries():
            self.target_elt = item
            super()._remove()
            before.append(self.diff["before"])
        self.diff["before"] = dict(sudo=before)
        self.diff["after"] = dict(sudo=[])

    def _run_post(self):
        if self.params["state"] == "present":
            for side in ("before", "after"):
                entry = self.diff[side]
                self.diff[side] = dict(sudo=[entry] if entry else [])

    def _get_obj_name(self):
        return ", ".join(f"{field}={self.params[field]!r}" for field in self.match_fields)

    def _log_fields(self, before=None):
        if before is not None:
            return super()._log_fields(before)
        return "".join(self.format_cli_field(self.obj, field) for field in SUDO_ENTRY_FIELDS if field not in self.match_fields)


def main():
    module = AnsibleModule(argument_spec=SUDO_ENTRY_ARGUMENT_SPEC, supports_check_mode=True)
    pfmodule = PFSenseSudoEntryModule(module)
    pfmodule.run(module.params)
    pfmodule.commit_changes()


if __name__ == "__main__":
    main()
