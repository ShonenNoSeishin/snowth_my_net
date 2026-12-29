# Integrations: Docker, Podman, Proxmox VE

[Français](../fr/integrations.md)

SNMP tells what the network sees: devices, ports, MAC addresses. The systems that run workloads
know more about them: which container listens on which port, which VM has which address. An
integration reads that inventory, read-only, with a credential of its own, and the
*Containers & VMs* page shows it. A container's ports become services at once: the image it
runs from names them with certainty, without a packet sent to it.

Every collect reads the integrations that are on, in the same process. *Read now* on the page,
or `snowth_my_net integrations read`, reads them at once.

## Adding one from the interface

On the *Containers & VMs* page, as an admin (with `web.actions`), *Manage the integrations*
asks for the password again (fifteen minutes, as for the SNMP page); then *Add an integration*:

1. Choose the kind and type the address, then *Next*.
2. For an `https://` address, the page shows the certificate the server presents: its SHA-256
   fingerprint, who it was issued to, until when. Compare the fingerprint with the server's own
   (the page says where to read it), then choose:
   * **Trust this certificate, and only it** — for a self-signed certificate (Proxmox VE out of
     the box). Any other certificate is refused before anything is sent.
   * **Signed by a known authority** — checked as a browser would.
   * **Do not check the certificate** — not recommended: whoever sits between this host and the
     server can read the token. The integration is then marked *certificate NOT verified* on the
     page and in the log at every read.
3. Give it a name and, for Proxmox VE, the API token. The token is written to
   `integration_secrets/<name>` in the state directory (mode 600) and never shown again.

It is read at once. Each line then says when it was last read and how it went, with
*Read now*, *Turn off* and, for one added there, *Remove*. A configured integration can be
turned off there too; its settings stay in the file.

## Proxmox VE

A read-only API token:

```bash
pveum user add snowth@pve --comment "snowth_my_net, read-only"
pveum acl modify / --users snowth@pve --roles PVEAuditor
pveum user token add snowth@pve snowth --privsep 1        # prints the secret once
pveum acl modify / --tokens 'snowth@pve!snowth' --roles PVEAuditor
```

The token is `snowth@pve!snowth=<secret>`. A privilege-separated token gets what both the user
and the token are granted, hence the two ACLs. Read: the nodes, every VM and LXC container with
its state and pool; the addresses of an LXC container; those of a VM through its QEMU guest
agent when it runs one and the token may ask it (`VM.Monitor` on Proxmox VE 8,
`VM.GuestAgent.Audit` on 9) — otherwise the MACs of its configuration, enough to find it in the
ARP tables.

On a cluster shared by several tenants, grant the roles on a pool (`/pool/<name>`) rather than
on `/`, so that one tenant's snowth never reads another's VMs.

In the configuration instead of the page:

```yaml
integrations:
  proxmox:
    - name: pve
      url: https://192.0.2.50:8006
      token_file: proxmox_token              # in general.secrets_dir, mode 600
      fingerprint: "AB:CD:…:EF:01"           # openssl x509 -in /etc/pve/local/pve-ssl.pem -noout -fingerprint -sha256
```

## Docker and Podman

**The Docker socket is root on its host**, read-only mount or not: whoever reaches it can start
a privileged container. Never give it to snowth directly. A general-purpose socket proxy that
allows "containers" is not enough either: it lets `GET /containers/<id>/json` through, whose
answer holds every environment variable of a container (passwords, tokens). The Compose stack
ships its own (`snowth_my_net docker-proxy`): it answers exactly `GET /containers/json` and
`GET /info`, trimmed of environments, mounts and labels, refuses everything else, runs as
`SNOWTH_UID` with the host's docker group (`DOCKER_GID` in `.env`), on an internal network that
only snowth and the interface join:

```bash
docker compose --profile docker-inventory up -d
```

then add a Docker integration at `http://docker-proxy:2375`, with the host's address so that
the published ports are tied to it. For another host, expose its engine over TLS with a client
certificate (`https://host:2376`, `ca_file`, `cert_file`, `key_file`), or run the same proxy
there behind a firewall. Podman's compatible API (`podman system service`) answers the same
calls.

Once an image is rebuilt, Docker lists the containers made from the old one by a digest
(`sha256:…`). The name is then read from the container itself; the proxy does that on its own
side and hands out the name alone.

Of a container's labels, only the Compose project and service are kept: the others hold host
paths and build details a report should not carry.

## What is kept

The `workloads` table of the state: kind (container, VM, LXC, host), name, the host it runs on,
state, image or system, Compose project or Proxmox pool, addresses, ports. A workload a source no
longer lists is shown as gone after two days and forgotten after thirty. `workloads.csv` and
the network summary carry them.
