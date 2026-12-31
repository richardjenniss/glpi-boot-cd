# glpi-boot-cd

A Debian 13 (trixie) live CD that adds three kinds of things to
[GLPI](https://glpi-project.org/):

- **The Windows PC it is booted on**, with its hardware, Windows version, product key and
  installed software.
- **A network device**, read over SNMP, with its ports, VLANs and socket types.
- **A patch panel template**, with a front and a rear socket for every port.

Windows drives are only ever opened read-only, and nothing is ever changed on a network
device. The network device scanner also [runs without the CD](#run-the-network-device-scanner-without-the-cd).

**Tested so far:** in virtual machines (BIOS, and UEFI with Secure Boot) against GLPI 12.0.3.
It has not been tried yet on real PCs, on a real Windows installation or with BitLocker, and
the scanner has only been run against recordings of real switches.

## What is in this repository

| Path | What it is |
| --- | --- |
| `build.sh`, `build.cmd` | Build the ISO on Linux or Windows |
| `config/includes.chroot/usr/local/sbin/win2glpi` | Adds the PC |
| `config/includes.chroot/usr/local/sbin/snmp2glpi` | Adds a network device |
| `config/includes.chroot/usr/local/sbin/panel2glpi` | Adds a patch panel template |
| `config/includes.chroot/usr/local/sbin/win2glpi-console` | The menu shown at boot |
| `config/` (the rest) | Packages, services and hooks for Debian's live-build |
| `tests/` | Tests that need no CD and no GLPI server |

The ISO itself is not here, because GitHub does not accept files over 100 MB in a repository.

## Build the ISO

You need internet access and about 10 GB of free disk space. Clone this repository, or use
**Code > Download ZIP** and unpack it, then:

- **Windows:** install Docker Desktop, start it, then double-click `build.cmd`.
- **Debian 13:** `sudo ./build.sh`
- **Other Linux with Docker:** `sudo ./build.sh`

The result is `win2glpi.iso`, with the full log in `build.log`. The build stops with an
error if the kernel or headers did not come from trixie-backports, or if a requested
package is missing.

If your GLPI server uses a certificate from an internal CA, first copy that CA
certificate (PEM, named `.crt`) into
`config/includes.chroot/usr/local/share/ca-certificates/`.

Write the ISO to a USB stick with Rufus (DD mode) or burn it to a CD or DVD. It is about
450 MB, so it fits on a 700 MB CD.

## Prepare GLPI

In **Setup > General > API**:

1. Under **Legacy API**, turn on **Enable Legacy REST API** (called **Enable Rest API**
   in GLPI 10).
2. Turn on **Enable login with credentials**.
3. Add or edit an API client whose IPv4 range covers the PCs you will boot. The
   default client only allows the server itself. If you give the client an application
   token, the CD asks for it.

The GLPI account needs a default profile that can create computers, components, software
and dropdown entries. Patch panel templates also need the rights to create data center
items and cables.

## What happens at boot

1. DHCP runs on every network interface. Wi-Fi has no way to enter a network name, so
   use a cable.
2. A menu asks whether to add this computer, a network device or a patch panel template.
   It comes back afterwards, so one boot can do them all.

### Add this computer

1. Hardware is read, then every Windows-related partition is listed.
2. The Windows OS volume is mounted read-only at `/mnt/windows`. If it is locked with
   BitLocker, you are asked for the recovery key.
3. The hostname, Windows version, product key and installed software are read from the
   offline registry.
4. You are asked for the GLPI server, user name and password.
5. The computer is created with its components, network ports, volumes, operating system
   and software. If its serial number or UUID is already in GLPI, you are asked first.

The product key is stored on the computer's **Operating systems** tab as the serial number.

A copy of the collected data is kept in `/root/win2glpi-report.json` until reboot. It
includes the product key. The password is never saved.

### Add a network device

1. Enter the device's IP address or DNS name, then its SNMP details (v1, v2c or v3).
2. The device is read. Its socket types are looked up by model on GitHub, in the NetBox
   device type library. Without internet access, the CD uses its own copy of the library.
3. Check the list of ports, sockets and VLANs, then log in to GLPI and confirm.
4. Enter the next device, or press Enter to go back to the menu.

Each socket's type goes in its comment. The socket model is left empty, because GLPI's form
for adding a cable hides sockets that have a model until you choose the same model there.

If the device is already in GLPI, it can be updated instead. An update also empties the
socket model that earlier versions filled in. An update makes each port's
VLANs match the device.

To refresh the CD's copy of the library before a build, clone
`https://github.com/netbox-community/devicetype-library`, copy
`config/includes.chroot/usr/local/sbin/snmp2glpi` to `snmp2glpi.py`, and run
`python3 -c 'import snmp2glpi as s; s.make_copy("devicetype-library", "library.json.gz")'`.
The file belongs in `config/includes.chroot/usr/local/share/snmp2glpi/`.

### Add a patch panel template

1. Enter the panel's rack units and number of ports, then choose RJ45 punch down or RJ45
   keystone. A template name is suggested.
2. Log in to GLPI and confirm. Enter the next panel, or press Enter to go back to the menu.

The template is a passive device template. Every port gets a front and a rear socket, since
a GLPI socket takes one cable. The port type is in each socket's comment. To add a real panel, go to **Assets > Passive devices**, click
**Add** and pick the template; the new panel gets its own copy of the sockets once saved.
GLPI does not show a Sockets tab on the template itself.

The program is `/usr/local/sbin/panel2glpi`. It uses `snmp2glpi` from the same folder.

## Run the network device scanner without the CD

The scanner is one Python file and runs on any computer with Python 3.11.5 or newer:

```
pip install pysnmp cryptography
python3 config/includes.chroot/usr/local/sbin/snmp2glpi
```

On Windows, use `python` instead of `python3`. It asks for everything it needs. Useful options:

- `--dry-run` scans a device and shows the result without using GLPI.
- `--offline` skips the online lookup of socket types.
- `--json FILE` also saves what was found to a file.

## Limits

- **Product keys:** Windows does not keep a usable key for KMS licences or for many digital
  licences. Those PCs show a generic key, which the CD labels, or none.
- **Installed software:** this is the classic installed-programs list. Microsoft Store
  apps are not included.
- **Intel RST / RAID:** drives in this mode may be invisible to Linux.
- **Recent changes:** after a crash or a Fast Startup shutdown, the last few registry
  changes may be missing. Use Restart or a full shutdown first if you can.
- **BitLocker:** with Secure Boot or boot-order changes, Windows may ask for its recovery
  key on the next start. Have it to hand.

## Test without a CD

`python3 tests/test_win2glpi.py` runs the PC and patch panel programs' logic against a mock
GLPI server. It needs `openssl`.

## Third-party parts

- [pysnmp](https://github.com/lextudio/pysnmp) and [pyasn1](https://github.com/pyasn1/pyasn1)
  are included under `config/includes.chroot/usr/local/lib/`, with their BSD licences.
- The socket types come from the
  [NetBox device type library](https://github.com/netbox-community/devicetype-library) (CC0).
