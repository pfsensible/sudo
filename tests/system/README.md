# pfSense system tests

The playbook installs `pfSense-pkg-sudo` if needed, manages a permission row
and the include position, checks the generated sudoers file, and removes the
test row.

## Appliance image

Reuse a prepared `pfsensible.core` test image, or prepare a dedicated disposable
pfSense VM with a BIOS boot, a VirtIO disk, WAN on `vtnet0` using DHCP, and LAN on
`vtnet1` at `192.168.100.2/24`. Enable SSH with root public-key login. The guest
needs PF, `/usr/local/bin/php`, and Python 3.7–3.12 under `/usr/local/bin`.

Install `files/seed.sh` in the guest as `/usr/local/etc/rc.d/pfsensible-ci.sh`
with mode `0700`, and create `/root/pfsensible-ci-appliance`. At boot, the script
reads the run's generated SSH public key from the seed CD. Shut down the guest
and export a self-contained qcow2 image. Use synthetic configuration and keep
production credentials out of the image.

The suite exercises local `config.xml`. If Nexus is installed, the playbook
stops it and disables its startup inside the disposable overlay, then verifies
that Nexus is no longer serving the configuration.

## Package selection

The runner defaults to `pfSense-pkg-sudo` based on the name in `galaxy.yml`.
Use `--package ''` for a smoke test without package setup. Overriding the
package with a different name also skips the sudo-specific tasks.

When a package is selected, the runner allows outbound traffic on the VM's WAN.
If the package is missing, the guest's configured repository must provide it and
its dependencies for the image's release. The playbook refreshes the package
catalogues before installing and retries while another process holds the lock.
The install step allows pkg to rebuild an incompatible catalogue and retries
if installation fails.

## Run locally

Install the host packages listed in `apt-packages.txt` and install the Python
requirements. Pass an uncompressed image to the runner.

```sh
python3 -m pip install -r tests/system/requirements.txt
python3 tests/system/run.py --image /path/to/pfsense-ci.qcow2
```

The runner boots a temporary overlay and writes logs to `tests/output/system`.
Use a new or empty `--output` directory for each image. Pass
`--expected-version` with the guest's exact `/etc/version` value to check the
image, for example `--expected-version 26.10-BETA`. Use a distinct `--ssh-port`
for each concurrent run.

If your tests use `pfsensible.core`, install the same Git branch as CI with
`ansible-galaxy collection install 'git+https://github.com/pfsensible/core.git,main'`,
or set `ANSIBLE_COLLECTIONS_PATH` to the directory containing its
`ansible_collections` tree. The runner searches the checkout under test first.

## Run in GitHub Actions

Set the repository Actions variable `PFSENSE_VM_MATRIX` to a nonempty JSON array
with one entry per prepared image. For example, replace the URLs and checksum
placeholders below with your own.

```json
[
  {
    "version": "2.9.1-RELEASE",
    "url": "https://images.example.org/pfsense-2.9.1.qcow2.xz",
    "sha256": "<SHA-256 of the downloaded 2.9.1 image>"
  },
  {
    "version": "26.10-BETA",
    "url": "https://images.example.org/pfsense-26.10-beta.qcow2.xz",
    "sha256": "<SHA-256 of the downloaded 26.10 beta image>"
  }
]
```

Use the exact value from `/etc/version`, including the suffix, and give each
entry a unique version. Each job verifies the booted guest version and uploads
`pfsense-system-evidence-<version>`. A failure leaves the other jobs running.

For a single image, leave `PFSENSE_VM_MATRIX` unset and set the repository
Actions variables `PFSENSE_VM_IMAGE_URL` and `PFSENSE_VM_IMAGE_SHA256`. The job
skips when both the matrix and single-image URL are unset. Each URL must use
HTTPS and each SHA-256 must be for the downloaded file, before decompression.
Downloads can be uncompressed qcow2 images or compressed with gzip or xz.
Set the optional `PFSENSE_PACKAGE` Actions variable to override the inferred
package name.
