# Copyright: (c) 2026, pfsensible contributors
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

from unittest.mock import DEFAULT, Mock
import xml.etree.ElementTree as ET

import pytest
from ansible.module_utils.basic import AnsibleModule
from ansible_collections.community.internal_test_tools.tests.unit.plugins.modules.utils import (
    AnsibleExitJson,
    AnsibleFailJson,
    exit_json,
    fail_json,
    set_module_args,
)
from ansible_collections.pfsensible.core.plugins.module_utils.pfsense import PFSenseModule
from ansible_collections.pfsensible.sudo.plugins.module_utils import sudo
from ansible_collections.pfsensible.sudo.plugins.modules import pfsense_sudo_advanced, pfsense_sudo_entry

CONFIG = "installedpackages/sudo/config"
ENTRY = dict(username="group:wheel", runas="user:root", nopasswd=False, cmdlist="/usr/bin/id")


@pytest.fixture
def appliance(tmp_path, monkeypatch):
    path = tmp_path / "config.xml"
    path.write_text("<pfsense><version>24.0</version><installedpackages><package><name>sudo</name></package></installedpackages></pfsense>")
    original_init = PFSenseModule.__init__
    sudoers = tmp_path / "sudoers"
    monkeypatch.setattr(sudo, "SUDOERS_PATH", str(sudoers))

    def apply_config(command, debug):
        assert "sudo_write_config();" in command and not debug
        if rows(path):
            # PHP copies over the existing inode when /tmp is a separate dataset.
            sudoers.write_text(str(rows(path)) + str(ET.parse(str(path)).findtext(CONFIG + "/add_includedir")))
        elif sudoers.exists():
            sudoers.unlink()
        return DEFAULT

    shell = Mock(side_effect=apply_config, return_value=(0, "", ""))

    def init(helper, module):
        original_init(helper, module, config=str(path), config_lock=str(tmp_path / "lock"), config_cache=str(tmp_path / "cache"))

    def serialize(filename):
        with open(filename, "rb") as source:
            tree = PFSenseModule._parse_config(source.read())
        tree.write(filename, encoding="utf-8")

    monkeypatch.setattr(AnsibleModule, "exit_json", exit_json)
    monkeypatch.setattr(AnsibleModule, "fail_json", fail_json)
    monkeypatch.setattr(PFSenseModule, "__init__", init)
    monkeypatch.setattr(PFSenseModule, "_validate_native_config", staticmethod(serialize))
    monkeypatch.setattr(PFSenseModule, "phpshell", shell)
    monkeypatch.setattr(PFSenseModule, "get_username", lambda self: "ansible")

    def run(module=pfsense_sudo_entry, changed=False, error=None, **params):
        before = path.read_bytes()
        shell.reset_mock()
        with set_module_args(params), pytest.raises(AnsibleFailJson if error else AnsibleExitJson) as result:
            module.main()
        data = result.value.args[0]
        if error:
            assert error in data["msg"]
        else:
            assert data["changed"] is changed
        if changed and not params.get("_ansible_check_mode"):
            shell.assert_called_once()
            assert "sudo_write_config();" in shell.call_args[0][0]
        else:
            assert path.read_bytes() == before
            shell.assert_not_called()
        return data

    return run, path, shell


def rows(path):
    return [PFSenseModule.element_to_dict(row) for row in ET.parse(str(path)).findall(CONFIG + "/row")]


def test_exact(appliance):
    run, path, unused_shell = appliance
    result = run(changed=True, _ansible_check_mode=True, **ENTRY)
    assert run(changed=True, **ENTRY)["diff"] == result["diff"]
    assert rows(path) == [dict(username="group:wheel", runas="user:root", cmdlist="/usr/bin/id")]
    run(**ENTRY)
    run(changed=True, **dict(ENTRY, nopasswd=True))
    run(changed=True, state="absent", **ENTRY)
    assert rows(path)[0]["nopasswd"] == "ON"
    run(state="absent", **ENTRY)


def test_settings_and_partial_update(appliance):
    run, path, unused_shell = appliance
    run(changed=True, **ENTRY)
    run(changed=True, **dict(ENTRY, username="user:admin", cmdlist="ALL"))
    original = rows(path)
    settings = dict(add_includedir="include_end")
    preview = run(pfsense_sudo_advanced, changed=True, _ansible_check_mode=True, **settings)
    assert preview["diff"] == dict(before={}, after=settings)
    run(pfsense_sudo_advanced, changed=True, **settings)
    run(pfsense_sudo_advanced, **settings)
    assert rows(path) == original
    key = dict(keys=["username", "runas"], username=ENTRY["username"], runas=ENTRY["runas"])
    run(changed=True, nopasswd=True, **key)
    assert rows(path) == [dict(original[0], nopasswd="ON"), original[1]]
    run(nopasswd=True, **key)
    run(changed=True, nopasswd=False, **key)
    assert rows(path) == original
    assert ET.parse(str(path)).findtext(CONFIG + "/add_includedir") == "include_end"


def test_multiple(appliance):
    run, path, unused_shell = appliance
    run(changed=True, **ENTRY)
    run(changed=True, **dict(ENTRY, cmdlist="/bin/ls"))
    match = dict(username=ENTRY["username"], keys=["username"])
    run(error="Found 2", **match)
    before = rows(path)
    result = run(state="absent", changed=True, _ansible_check_mode=True, **match)
    assert result["diff"] == dict(before=dict(sudo=before), after=dict(sudo=[]))
    run(state="absent", changed=True, cmdlist="/bin/ls", **match)
    assert rows(path) == []
    run(state="absent", **match)


@pytest.mark.parametrize(
    "params,error",
    [
        (dict(keys=[]), "nonempty"),
        (dict(keys=["username", "username"]), "distinct"),
        (dict(keys=["runas"]), "matching"),
        (dict(keys=["username"], username="user:root"), "creation"),
        (dict(ENTRY, username="user:ALL"), "username"),
        (dict(ENTRY, runas="root"), "runas"),
        (dict(ENTRY, cmdlist=""), "cmdlist"),
        (dict(ENTRY, cmdlist="/bin/ls, id"), "cmdlist"),
        (dict(ENTRY, cmdlist="/bin/ls\nALL"), "cmdlist"),
    ],
)
def test_invalid(appliance, params, error):
    appliance[0](error=error, **params)


def test_package_missing(appliance):
    run, path, unused_shell = appliance
    path.write_text("<pfsense><version>24.0</version></pfsense>")
    run(error="Unable to find package sudo", **ENTRY)
    run(pfsense_sudo_advanced, error="Unable to find package sudo", add_includedir="none")


def test_apply_failure(appliance):
    run, unused_path, shell = appliance
    shell.return_value = (1, "", "error")
    result = run(error="failed to apply", changed=True, **ENTRY)
    assert result["changed"] and result["rc"] == 1


def test_default_rows_and_boolean_key(appliance):
    run, path, unused_shell = appliance
    run(changed=True, **dict(ENTRY, username="user:admin", cmdlist="ALL"))
    run(changed=True, **dict(ENTRY, nopasswd=True))
    run(**dict(ENTRY, username="user:admin", cmdlist="ALL"))
    run(keys=["nopasswd"], nopasswd=False, state="absent", changed=True)
    assert len(rows(path)) == 1
    assert rows(path)[0]["nopasswd"] == "ON"


def test_blank_command_list(appliance):
    run, path, unused_shell = appliance
    run(changed=True, **dict(ENTRY, cmdlist="ALL"))
    tree = ET.parse(str(path))
    tree.find(CONFIG + "/row/cmdlist").text = ""
    tree.write(str(path))
    run(**dict(ENTRY, cmdlist="ALL"))
    run(changed=True, **dict(ENTRY, cmdlist="ALL", state="absent"))
    assert rows(path) == []


def test_in_place_write_and_silent_rejection(appliance, tmp_path):
    run, unused_path, shell = appliance
    run(changed=True, **ENTRY)
    sudoers = tmp_path / "sudoers"
    inode = sudoers.stat().st_ino
    run(changed=True, keys=["username"], username=ENTRY["username"], cmdlist="/bin/ls")
    assert sudoers.stat().st_ino == inode
    shell.side_effect = None
    result = run(changed=True, error="sudoers was not rewritten", keys=["username"], username=ENTRY["username"], nopasswd=True)
    assert result["changed"]
    run(changed=True, error="failed to apply", keys=["username"], username=ENTRY["username"], state="absent")
