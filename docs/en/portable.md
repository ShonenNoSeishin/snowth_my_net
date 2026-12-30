# The portable edition: an audit from a laptop

[Français](../fr/portable.md)

One folder to copy on a Windows or Linux computer: no Docker, no administrator rights, nothing
installed. Each audit is a *mission*: one encrypted file, opened with its password.

## Start it

* **Windows**: double-click `snowth-portable.cmd`.
* **Linux**: `./snowth-portable.sh`.

The browser opens on the start page. The first start needs the network, once: it downloads
[uv](https://docs.astral.sh/uv/) (checked against a SHA-256 written in the script), a Python and
the libraries of `uv.lock` (each checked against its hash), into `.portable/` in the folder,
about 200 MB. After that it works offline. Do that first start before going on site, and again if
the folder moved.

Service scans need [nmap](https://nmap.org/download.html) installed on the computer; everything
else works without it.

## A mission

1. **New mission**: a name, a password (12 characters at least), the ranges, the starting
   switches, the SNMP credentials. The first collect starts at once, then one every ten minutes.
2. The interface is the usual one, with a **Mission** tab:
   * *Export a zip* writes the report and every file into `exports/`;
   * *Save and close* puts everything back into the encrypted file, to come back later;
   * **Finish the audit** asks for the password, exports a last zip, reads it back, then erases
     the mission: data, credentials, encrypted file. If the export fails, nothing is erased.

An integration (Docker, Proxmox VE) comes back switched off when its mission is opened again:
turn it on after a look at its address. Open a mission someone else made only if you trust them:
it is refused if it holds anything to run, but it does choose which ranges are queried.

The password is kept nowhere: lost, the mission is lost. The name of a mission is the name of
its file, which anyone holding the computer can read: prefer a code to a client's name. The zip
of an export is not encrypted: it is what you hand over.

## Update it

The foot of the start page shows the version. **Look for an update** asks for the latest release,
and only when you press it: nothing is sent, nothing is checked in the background. Without
Internet, copy the files of a release (`manifest.json`, `manifest.sig`, `snowth-portable.zip`)
into a folder named `updates` next to `snowth-portable.cmd`: they are used instead.

A release is installed only if it is signed with the key this copy knows, is newer, and holds the
very files that were signed. Then the program stops: start it again. The first start after an
update may need the network, when the libraries changed.

**Back to version …**, on the same page, puts the previous version back. If the new one does not
even start: `snowth-portable.cmd --rollback` (`./snowth-portable.sh --rollback`). An update cut
short, by a power failure for instance, is undone at the next start. Missions and exports are
never touched; but a mission opened with a newer version may not open with an older one.

## What is protected, and what is not

| | |
|---|---|
| The mission file (`missions/<name>.snowth`) | AES-256-GCM, key derived by scrypt (128 MiB). A changed byte is refused. |
| The SNMP credentials typed in the form | In that file and in memory only, never on the disk in clear. |
| The data while a mission is open | Linux: in memory (`/dev/shm`; the system may swap it, so encrypt the swap). Windows: a folder Windows encrypts for your account (EFS), where the edition has it. Otherwise a temporary folder in clear: the Mission tab says so, and BitLocker is then what protects it. |
| The pages | On `127.0.0.1` only, behind a link with a random token, then the mission password. |

While open, a mission is saved within a minute of each change, and once more when the window is
closed or the computer shuts down. What a crash left behind is wiped at the next start.

A lost laptop with its missions closed gives away their names and nothing else. A computer
already controlled by someone else protects nothing while a mission is open.
