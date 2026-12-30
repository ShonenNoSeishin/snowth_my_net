# Configuration reference

One YAML file (`snowth_my_net init` writes a commented example). Unknown keys are errors, with a
suggestion when a key looks like a typo; `snowth_my_net check` validates the file and tests every
device. Every default is generic: nothing is tuned for a particular network.

**Where the file is looked for:** `--config` > `$SNOWTH_CONFIG` > `./snowth_my_net.yml` >
`/etc/snowth_my_net/config.yml`.

**Durations** are seconds or `30s`, `10m`, `24h`, `7d`. **Addresses** accept an IP or a CIDR.

**Secrets never go in this file.** Communities, SNMPv3 keys, tokens and passwords are read from a
file (`*_file`, relative paths are relative to `general.secrets_dir`) or an environment variable
(`*_env`). Writing `community:`, `auth_key:`, `token:`… is refused (exit code 2). A secret file
readable by group or others triggers a warning; BOM and trailing CR/LF are removed.

**Paths precedence** (`state_dir`, `output_dir`, `secrets_dir`, `extensions_dir`): command-line
option > environment variable (`SNOWTH_STATE_DIR`, `SNOWTH_OUTPUT_DIR`, `SNOWTH_SECRETS_DIR`,
`SNOWTH_EXTENSIONS_DIR`) > this file > default. Relative paths in the file are relative to the
file's directory. This lets one file serve a host installation and the container.

**Manual settings** made in the terminal interface or with `snowth_my_net device set` take
precedence over `devices:` entries, key by key (see `devices`).

## `version`

| Key | Default | Description |
|---|---|---|
| `version` | `1` | Format version of this file. |

## `general`

| Key | Default | Description |
|---|---|---|
| `general.state_dir` | `/var/lib/snowth_my_net` | State: `state.sqlite`, `state.lock`, updated vendor database. Must be on a local disk (the lock uses `flock`). |
| `general.output_dir` | `<state_dir>/output` | CSV, JSON and map outputs. |
| `general.secrets_dir` | `/etc/snowth_my_net/secrets` | Base of relative `*_file` secret paths. |
| `general.extensions_dir` | `<config dir>/extensions` | Custom collectors and reports (`*.yml`), Python extensions (`*.py`), see [extensions](extensions.md). |
| `general.python_extensions` | `[]` | Python extensions to load, by name: `<extensions_dir>/<name>.py` or an installed entry point. Nothing is imported unless listed. |
| `general.log_file` | none | Also log to this file (rotated 10 MB × 5). Logs always go to stderr. |
| `general.log_level` | `info` | `debug`, `info`, `warning`, `error`. |
| `general.language` | `auto` | Language of the terminal interface, and of the explanation it shows for a node: `auto` (from `LANG`), `fr`, `en`. The CLI (`explain`, logs, `--json`) stays in English. |
| `general.device_name.strip_domain` | `first_dot` | Device names: `first_dot` keeps what precedes the first dot (unless the sysName is an IP), `suffixes` removes `domain_suffixes`, `none` keeps the sysName. |
| `general.device_name.domain_suffixes` | `[]` | Suffixes removed when `strip_domain: suffixes`. |
| `general.device_name.duplicate_names` | `suffix_ip` | Two devices with the same name get ` (IP)` appended (`keep` disables it). The name is the join key of `nodes.csv` and `links.csv`. |
| `general.lock_wait.collect` | `60` | How long a `collect` waits for another run before exiting with code 3. |
| `general.lock_wait.default` | `900` | Same for `export`, `push`, `run`, `discover` (they often start at the same minute as a collect). |
| `general.run_timeout` | `3000` | Budget of a whole collect. |
| `general.weak_communities` | `[public]` | Communities the SNMP audit (`audit`, or the button on the SNMP page) tries on every polled address, to name the devices that still answer to them. They are never used to collect. |
| `general.retention_days` | `90` | Devices, neighbours, custom values and runs not seen for that long are forgotten. |
| `general.snmp.port` | `161` | UDP port for seeds without a port, explored neighbours and sweeps. |
| `general.snmp.timeout` | `3` | Per request, seconds. |
| `general.snmp.retries` | `1` | Retries per request. |
| `general.snmp.probe_timeout` | `2` | Timeout when trying credentials (no retry). A wrong v2c community is silence, so keep it short and use `credentials[].scope`. |
| `general.snmp.max_repetitions` | `25` | GETBULK size. Lower it for fragile agents. |
| `general.snmp.use_bulk` | `true` | `false`: GETNEXT only (agents with broken GETBULK). |
| `general.snmp.concurrency` | `16` | Devices polled in parallel. |
| `general.snmp.per_device_concurrency` | `1` | Simultaneous requests to one device (1 = never a burst). |
| `general.snmp.pace_ms` | `0` | Minimum pause between two requests to the same device. |
| `general.snmp.table_timeout` | `180` | Budget per table; rows received before the timeout are kept (status `partial`). |
| `general.snmp.device_timeout` | `600` | Budget per device. |
| `general.snmp.max_rows_per_table` | `500000` | Safety stop against agents looping forever. |

## `credentials`

An ordered list. For each address, the credential that worked last time is tried first, then
every credential whose `scope` contains the address, in order. SNMPv3 authPriv is recommended:
v2c sends its community in clear text (`check` warns about it).

| Key | Default | Description |
|---|---|---|
| `credentials[].name` | required | Name shown in logs and outputs (never the secret). |
| `credentials[].version` | required | `2c` or `3`. |
| `credentials[].scope` | `[]` (all) | Addresses/CIDRs where this credential is tried. A credential with no scope is never sent to an address that only a neighbour (LLDP/CDP) announced: give it a scope to let it follow neighbours. |
| `credentials[].community_file` | | v2c community, from a file. |
| `credentials[].community_env` | | v2c community, from an environment variable. |
| `credentials[].username` | | SNMPv3 user. |
| `credentials[].auth_protocol` | | `md5`, `sha`, `sha224`, `sha256`, `sha384`, `sha512`. |
| `credentials[].auth_key_file` | | SNMPv3 authentication key (at least 8 characters). |
| `credentials[].auth_key_env` | | Same, from the environment. |
| `credentials[].priv_protocol` | | `des`, `3des`, `aes128`, `aes192`, `aes256` (Blumenthal), `aes192c`, `aes256c` (Cisco key extension). Requires `auth_protocol`. |
| `credentials[].priv_key_file` | | SNMPv3 privacy key. |
| `credentials[].priv_key_env` | | Same, from the environment. |

## `discovery`

| Key | Default | Description |
|---|---|---|
| `discovery.seeds` | `[]` | Starting points: IPs, host names (resolved at every run), `host:port`. Seeds may be outside `allowed`, never inside `exclude`. |
| `discovery.allowed` | `[]` | Ranges where devices may be queried (neighbours, sweeps, known devices): a list of networks, or the word `all` for every IPv4 and IPv6 address. Empty: only the seeds. With `all`, an address a neighbour announces is polled wherever it points and receives the credentials tried against it — keep `discovery.exclude` for what must never be reached. |
| `discovery.exclude` | `[]` | Addresses/ranges never queried. |
| `discovery.follow_neighbors` | `true` | Explore LLDP/CDP neighbours (breadth-first) during `collect` and `discover`. |
| `discovery.max_depth` | `3` | Hops from a seed. |
| `discovery.follow_capabilities` | `[bridge, router, wlan_ap]` | Only neighbours announcing one of these are probed; phones and stations never are. |
| `discovery.sweep` | `[]` | Ranges probed actively (inside `allowed`, at most 65536 addresses). |
| `discovery.sweep_rate` | `50` | Probes per second during a sweep. |
| `discovery.sweep_interval` | `86400` | Minimum time between two sweeps (a `collect` sweeps only when due; `discover` always). |
| `discovery.forget_after_days` | `90` | Discovered addresses that never answer again are forgotten (seeds and addresses added by hand are kept). |

## `devices`

Per-device settings, by IP or CIDR. Every entry containing the address applies; the most
specific wins key by key (a /32 beats a /24). Manual settings (TUI, `device set`) win over this
section. **The type never prevents a collection**: standard MIBs are always attempted unless a
function is `off`.

| Key | Default | Description |
|---|---|---|
| `devices[].address` | required | IP or CIDR. |
| `devices[].name` | sysName | Name in every output. |
| `devices[].type` | detected | `switch`, `router`, `firewall`, `wireless`, `server`, `printer`, `facility`, `other`. A label only. |
| `devices[].credential` | automatic | Use only this credential. |
| `devices[].features.entity` | `auto` | ENTITY-MIB (model, serial). `auto`: try, silent if absent; `force`: absence is an error (exit 1); `off`: never query. |
| `devices[].features.interfaces` | `auto` | IF-MIB. |
| `devices[].features.ipaddr` | `auto` | Device addresses (IP-MIB). |
| `devices[].features.fdb` | `auto` | MAC tables (Q-BRIDGE, BRIDGE, Cisco per-VLAN). |
| `devices[].features.arp` | `auto` | ARP/NDP tables (both IP-MIB tables, always). |
| `devices[].features.lldp` | `auto` | LLDP neighbours: LLDP-MIB, or LLDP-V2-MIB (802.1AB-2009) when the agent serves that one instead. |
| `devices[].features.cdp` | `auto` | CDP neighbours. |
| `devices[].vlan_indexing` | `auto` | Cisco per-VLAN bridge instances (`community@vlan`, SNMPv3 context `vlan-N`): `auto` uses them when CISCO-VTP-MIB answers and Q-BRIDGE is empty; `cisco` always; `off` never. A collect warns when a VLAN that carries ports returned no MAC at all — the shape of an instance that was not read — and `cisco` is what reads it. |
| `devices[].vrfs` | `auto` | ARP caches of non-global VRFs, read in their own SNMP context: `auto` reads the VRFs the device lists (CISCO-VRF-MIB, then MPLS-L3VPN-STD-MIB), `off` reads only the global table, or give the context names to read (`[blue, dmz]`). The context name must match the VRF name; with SNMPv2c the community `community@vrf` is used. |
| `devices[].uplinks` | `[]` | Ports (by name) always treated as uplinks. |
| `devices[].access_ports` | `[]` | Ports always treated as access ports (e.g. a server LACP bond). |
| `devices[].uplink_mac_threshold` | `nodes.uplink_mac_threshold` | Per-device threshold. |
| `devices[].snmp.timeout` | global | Per-device override of `general.snmp.timeout`. |
| `devices[].snmp.retries` | global | Override. |
| `devices[].snmp.max_repetitions` | global | Override (lower it for firewalls). |
| `devices[].snmp.use_bulk` | global | Override. |
| `devices[].snmp.per_device_concurrency` | global | Override. |
| `devices[].snmp.pace_ms` | global | Override (spare a firewall CPU). |
| `devices[].snmp.table_timeout` | global | Override. |
| `devices[].snmp.device_timeout` | global | Override. |
| `devices[].snmp.max_rows_per_table` | global | Override. |
| `devices[].driver` | `auto` | Vendor driver: `auto` (chosen by sysObjectID), `none`, or a driver name (`fortinet`, `sophos`, `mikrotik`, `cisco-wlc`, or one of a Python extension) to use it whatever the device announces. See [drivers](drivers.md). |
| `devices[].tolerate_failure` | `false` | The device stays in the outputs; its failure does not set exit code 1. |
| `devices[].ha_mode` | members | On a cluster virtual IP: `members` polls the member addresses (the VIP becomes an alias), `vip` polls the VIP. |
| `devices[].disabled` | `false` | Never poll this address. |

## `nodes`

How MAC and ARP observations become node positions (see `explain`).

| Key | Default | Description |
|---|---|---|
| `nodes.uplink_mac_threshold` | `50` | A port with more learned MACs in the last walk is a (soft) uplink: a safety net for uplinks without LLDP. High on purpose: an AP, a hypervisor or a desk switch legitimately carries many MACs. Nothing is deleted when it fires — the sighting stays, `explain` shows it with its reason — but a MAC seen only there has no position. `show uplinks` lists what it decides and what each decision costs. |
| `nodes.lag_is_uplink` | `false` | Treat every link aggregation as an uplink. Rarely needed: a trunk inherits the LLDP/CDP neighbours of its member ports, so a switch-to-switch trunk is recognised even when it carries few MACs. Set it when your trunks carry no LLDP at all. |
| `nodes.ap_ports_are_access` | `true` | A port leading to an unpolled access point is an access port (Wi-Fi clients are located there). |
| `nodes.uplink_fallback` | `false` | A MAC seen only behind soft uplinks (threshold, unpolled bridge) is placed on the one with the fewest MACs (`position_kind: behind_uplink`). Default: no position. **Turn it on for parity with a tool that reports the learning port**: an unmanaged switch crowded enough to trip the threshold otherwise leaves everything behind it without a port. `show uplinks` counts what it would recover. A device behind a switch that *is* polled is never placed this way — its real port comes from that switch. |
| `nodes.include_unlocated` | `true` | Rows without switch/port in `nodes.csv` (ARP only, or only behind uplinks). |
| `nodes.include_device_macs` | `false` | Keep the MACs of polled devices as nodes. |
| `nodes.positions` | `all` | `all`: one row per known position (roaming history, most recent first); `current`: only the latest. With `all`, the same MAC can have a row per historical port: a port it left is dropped only when a hard uplink heard the MAC later. |
| `nodes.retention_days` | `30` | MAC/ARP observations older than that are purged. |
| `nodes.prefer_ipv4` | `true` | The current IP is IPv4 when one was seen recently. |
| `nodes.include_link_local_only` | `false` | List a MAC known by nothing but a link-local address, in a neighbour cache: no port, and nothing to reach it by. Off, because every IPv6 host leaves such an entry, so a router that keeps a neighbour cache produces hundreds of these rows, each one a MAC and six empty columns. `explain` still answers for them, and any other evidence brings the row back. |
| `nodes.elect_link_local` | `false` | May a link-local (`fe80::`) address be the current IP? Off: it stays in the list of addresses, in `explain` and in `snapshot.json`, but is never elected — nothing routes to it, no name resolves it, and no importer can use it. Whether it repeats the MAC (`fe80::1e0b:8bff:fec0:eb62` for `1c:0b:8b:c0:eb:62`) or carries a random identifier, as Windows makes them, an empty IP then honestly means no usable address was seen. |
| `nodes.current_ip_window` | `86400` | Candidates for the current IP: seen within this window of the newest one. |
| `nodes.current_ip_max_age` | `604800` | An address seen longer ago than this before the node's own freshest sighting is not elected (an ARP cache that kept one for weeks). |
| `nodes.ip_churn_min` | `3` | A MAC seen with this many distinct IPv4 addresses within `nodes.ip_churn_days` is flagged "address changes often" (Nodes view, `ip_churn` report field). It says the address moves, never why. |
| `nodes.ip_churn_days` | `604800` | The window, counted back from the MAC's own freshest address. |
| `nodes.max_ips_per_mac` | `3` | A MAC with more distinct addresses than this (proxy-ARP, gateway, hypervisor), or two addresses seen at the same instant, is given none: the cell stays empty rather than naming the wrong one. |
| `nodes.live_port_max_age` | `604800` | A MAC once heard on a switch port, that no switch has listed for longer than this before the last full collect while an ARP cache still holds it, is memory and not live (an ARP entry kept for weeks). `0` turns the rule off. A MAC never heard on a port is not concerned. |
| `nodes.transit_window` | `1800` | A MAC seen on two access ports within this window stays on the port with the fewest MACs; the other is transit. |
| `nodes.ignore_macs` | `[]` | MACs never reported. |
| `nodes.ignore_mac_prefixes` | VRRP, HSRP, GLBP | Prefixes never reported (nibble precision): `00:00:5e:00:01`, `00:00:5e:00:02`, `00:00:0c:07:ac`, `00:00:0c:9f:f`, `00:05:73:a0`, `00:07:b4:00`. |

## `dns`

| Key | Default | Description |
|---|---|---|
| `dns.enabled` | `true` | Reverse (PTR) lookups of node IPs at export time. |
| `dns.resolvers` | system | Resolver IPs (a container can query the internal DNS directly). `dns check IP` says which ones are in use and what they answer. |
| `dns.timeout` | `2` | Per lookup. |
| `dns.concurrency` | `20` | Parallel lookups. |
| `dns.cache_ttl` | `86400` | Lifetime of a found name. |
| `dns.negative_ttl` | `3600` | Lifetime of "no name" / timeout. |
| `dns.budget` | `120` | Total time for lookups per export; the rest waits for the next export. |
| `dns.strip_domain` | `false` | Keep only the host part in `DNS Name`. |

## `names`

Asking a host its own name, when no DNS zone holds it — what `nbtstat -A` and a scanner do.
Off by default: it sends a packet to every node rather than to the devices being polled, a
NetBIOS sweep looks like reconnaissance to an IPS, and a name a host states about itself is
weaker evidence than one a zone holds. `dns probe IP` says which protocol answers on a network
before any of this is turned on.

| Key | Default | Description |
|---|---|---|
| `names.probe` | `[]` | Protocols to ask with: `netbios` (UDP/137), `llmnr` (UDP/5355), `mdns` (UDP/5353). Empty: nothing is asked. |
| `names.networks` | `[]` | Only ask inside these networks: a list, or the word `all` for every address. Empty means the same as `all`, but `check` asks you to write the choice down — a question sent where a firewall drops it costs the whole timeout. |
| `names.at_export` | `true` | Ask while exporting too. `false` leaves the asking to `names ask` — scheduled with `schedule.names`, or from the *Ask names* button — so that an export stays fast. |
| `names.timeout` | `1` | Per question. |
| `names.budget` | `60` | Total time per export and per protocol; the rest waits for the next export. |
| `names.cache_ttl` | `86400` | Lifetime of a name that was found. |
| `names.negative_ttl` | `3600` | Lifetime of a silence. |

A NetBIOS answer also states the adapter's own address: when it contradicts the MAC of the row
being named, the answer came from something else and the name is dropped.

## `services`

Which services the hosts run: a TCP port scan (nmap, without privilege), then the tool's own
rules name each open port — SSH, a Grafana page, a printer, a database — with how sure it is.
Off by default: it opens connections to many ports of every host, which an IDS reads as
reconnaissance. Only what `discovery` may query is scanned, at a capped rate, at night
(`services.every`, `services.at`), a little at a time. An admin can change when it runs and how hard it knocks on the Services page; that choice is kept in the state directory and wins over this file until *back to the configuration file*.

Four UDP services are asked too, each in its own protocol: DNS, NTP, SNMP (the SNMPv3 discovery,
which needs no secret) and SIP. The first page of an open port nmap could not name is read, except
on the raw ports of printers, which would print the question.

| Key | Default | Description |
|---|---|---|
| `services.enabled` | `false` | Schedule the scan, show the Services page with data, add `services.csv` to the exports. |
| `services.every` | `daily` | `daily` or `weekly`; the scheduler asks every half hour whether the time has come. A run missed by more than two hours (the machine was off) waits for the next one rather than scanning in work hours. |
| `services.at` | `02:00` | Local time, on the hour or the half hour. |
| `services.weekday` | `sun` | For `weekly`: `mon` … `sun`. |
| `services.targets` | `known` | `known`: the addresses the tool already knows (polled devices, nodes seen in ARP) — quiet and quick. `ranges`: every address of `services.ranges` — finds hosts nothing else saw, slower and noisier. |
| `services.ranges` | `[]` | For `targets: ranges`; empty: `discovery.allowed`. A /16 at most per run. |
| `services.profile` | `common` | `quick` (100 ports), `common` (1000 ports, versions), `all` (65535 ports, versions). |
| `services.rate` | `500` | Connections started a second for the whole scan, at most. |
| `services.http_probe` | `true` | Read the title and the Server header of the web pages found: they name the application behind a proxy. |
| `services.max_duration` | `10800` | A run stops there and the next one goes on from where it stopped. |
| `services.stale_after` | `1209600` | A service no scan found since then is shown as gone (14 days). |
| `services.forget_after` | `7776000` | … and forgotten after that (90 days). |
| `services.definitions` | `[]` | More rule files (YAML, relative to the configuration); a rule with the id of a shipped one replaces it. Format: `src/snowth_my_net/services/definitions.yml`. |

## `integrations`

Inventories read from the systems that run them: [integrations.md](integrations.md). Each one is
also manageable on the *Containers & VMs* page, where more can be added without editing this
file (they are then kept in the state directory).

| Key | Default | Description |
|---|---|---|
| `integrations.docker[].name` | — | A short lower case word. |
| `integrations.docker[].url` | `unix:///var/run/docker.sock` | `unix://`, `http://` (a read-only socket proxy, e.g. `http://docker-proxy:2375`) or `https://` (the engine's TLS port). |
| `integrations.docker[].host_address` | — | The host's own address, where the published ports answer. |
| `integrations.docker[].ca_file` | — | `https`: the CA of the engine, relative to `general.secrets_dir`. |
| `integrations.docker[].cert_file` | — | `https`: client certificate for mutual TLS. |
| `integrations.docker[].key_file` | — | … and its key. |
| `integrations.docker[].insecure` | `false` | `https`: accept any certificate. Not recommended. |
| `integrations.proxmox[].name` | — | A short lower case word. |
| `integrations.proxmox[].url` | — | `https://host:8006`. |
| `integrations.proxmox[].token_file` | — | A file holding `user@realm!id=secret` (PVEAuditor). |
| `integrations.proxmox[].token_env` | — | … or a variable holding it. |
| `integrations.proxmox[].fingerprint` | — | SHA-256 of a self-signed certificate (`AB:CD:…`): only that certificate is accepted. |
| `integrations.proxmox[].ca_file` | — | Or the CA that signed it. Neither: the system's CAs. |
| `integrations.proxmox[].insecure` | `false` | Accept any certificate: whoever sits in the path can read the token. Not recommended. |

## `oui`

| Key | Default | Description |
|---|---|---|
| `oui.file` | embedded | Explicit vendor database (TSV.gz produced by `oui-update`). |
| `oui.clean_names` | `true` | `Cisco Systems, Inc` → `Cisco Systems`. |
| `oui.urls` | IEEE MA-L, MA-M, MA-S | Sources of `oui-update` (HTTPS only). |

## `export`

| Key | Default | Description |
|---|---|---|
| `export.files` | all but `ports` | `devices`, `nodes`, `links`, `ports`, `snapshot`, `map`, `services`. `ports` (`ports.csv`, one row per port) is written only when listed; `services` (`services.csv`) whenever `services.enabled`. |
| `export.report` | `true` | Write `report.html` with the other files: the whole network on one page (overview, topology, devices, services, links, unreachable, nodes), one file with no script, to read, send or print. |
| `export.allow_empty` | `[]` | CSV files allowed to have no data row. Otherwise an empty CSV is neither written over the previous one nor pushed, and the command exits 1. |
| `export.csv.line_terminator` | `crlf` | `crlf` (RFC 4180) or `lf`. |
| `export.csv.formula_safe` | `true` | A text cell starting with `=`, `+`, `-` or `@` (a name a host announced) gets a leading apostrophe, so a spreadsheet never runs it. `false` for an importer that cannot take it. |
| `export.nodes.local_macs` | `keep` | `skip` leaves the locally administered MACs (a phone's private address, but also containers and VMs) out of `nodes.csv` and the map. Nothing is merged either way: a rotated MAC is another node. |
| `export.nodes.live_only` | `true` | `nodes.csv` and the map carry the nodes seen at the last full collect, not the memory kept for `nodes.retention_days`. `false` brings the memory back. |
| `export.devices.include_type` | `true` | Trailing `"Device Type"` column. |
| `export.nodes.include_name` | `false` | Add a first `Name` column to `nodes.csv` with the names given by hand (`node name`). Off by default so that an importer keeps reading the same columns. |
| `export.nodes.include_description` | `false` | The same, for the descriptions (`node describe`). |
| `export.nodes.merge_hostnames` | `true` | `DNS Name` carries the best of the three: written by hand, else the reverse lookup, else the `sysName` of a polled device, else what the host states about itself. `false` keeps the reverse lookup alone. `snapshot.json` always records which source was used. |
| `export.links.include_endpoints` | `false` | Include phones and stations in `links.csv` and the map. |
| `export.map.formats` | `[dot, mmd, html]` | Map files. |
| `export.map.endpoints` | `none` | End hosts on the map: `none`, `grouped` (one bubble per port), `all` (grouped above 2000 hosts). |

## `push`

See [formats](formats.md#http-push) for the protocol.

| Key | Default | Description |
|---|---|---|
| `push.targets[].name` | required | Target name (`push --target`). |
| `push.targets[].url` | required | `https://…` (or `http://`, warned). |
| `push.targets[].files` | `[devices, nodes]` | Files sent one by one, in this order. |
| `push.targets[].auth.bearer_token_file` | | `Authorization: Bearer …`, token from a file. |
| `push.targets[].auth.bearer_token_env` | | Same, from the environment. |
| `push.targets[].auth.basic.username` | | Basic authentication user. |
| `push.targets[].auth.basic.password_file` | | Basic password from a file. |
| `push.targets[].auth.basic.password_env` | | Same, from the environment. |
| `push.targets[].headers.<name>.file` | | Extra header whose value comes from a file (e.g. an API key). |
| `push.targets[].headers.<name>.env` | | Same, from the environment. |
| `push.targets[].multipart_field` | `file` | Form field of the file. |
| `push.targets[].extra_fields` | `{}` | Additional (non-secret) form fields. |
| `push.targets[].tls_verify` | `true` | `false` accepts any certificate (warned at every push). Prefer `ca_bundle`. |
| `push.targets[].ca_bundle` | system | CA file for an internal or self-signed certificate. |
| `push.targets[].timeout` | `120` | Per request. |
| `push.targets[].retries` | `0` | Retries on network errors, 429 (`Retry-After`), 502, 503, 504 only. Never on 413 or other 4xx. |
| `push.targets[].wait` | `false` | Wait for 202 jobs (as `--wait`), for scheduled runs. |
| `push.targets[].poll.url` | required | Job URL with `{id}`. |
| `push.targets[].poll.id_field` | `id` | Dotted path of the job id in the 202 JSON body. |
| `push.targets[].poll.status_field` | `status` | Dotted path of the status in the job JSON. |
| `push.targets[].poll.pending` | `[queued, running]` | Keep polling. |
| `push.targets[].poll.success` | `[done]` | Success; any other status is a failure. |
| `push.targets[].poll.interval` | `5` | Between polls. |
| `push.targets[].poll.timeout` | `1800` | Give up after. |

## `schedule`

Declared once, used by both deployments: `snowth_my_net cron print` for the host cron, the
container's scheduler at start-up.

| Key | Default | Description |
|---|---|---|
| `schedule.collect` | `*/10 * * * *` | Frequent: firewalls expire ARP entries within minutes, and the state accumulates observations between exports. `null` disables it. |
| `schedule.export_push` | `0 11,18 * * *` | `run --no-collect` (export, then push when targets exist). |
| `schedule.names` | none | `names ask`: ask every node its own name, answers cached. Needs `names.probe`, or the switch of the Features page; without either it does nothing and `check` says so. |
| `schedule.timezone` | process time zone | Only used to interpret the schedule (`CRON_TZ`); every output is UTC. |
| `schedule.health_max_age` | `auto` | Allowed age of the last successful collect for `health`; `auto` = twice the longest gap of `schedule.collect`. |

## `web`

Read-only web interface (`snowth_my_net web`, or the `web` service of Compose), see
[web](web.md).

| Key | Default | Description |
|---|---|---|
| `web.bind` | `127.0.0.1` | Address it listens on. Use `0.0.0.0` only with accounts, behind a TLS reverse proxy. |
| `web.port` | `8080` | Port it listens on. In Docker the container always listens on 8080 and `SNOWTH_WEB_PORT` chooses the host port. |
| `web.node_limit` | `2000` | Rows sent to the browser on the Nodes page; the page says when it truncates. |
| `web.auth.users` | `[]` | Accounts of the interface. Empty: no login, and the interface is read-only (no names, buttons, import or scan). |
| `web.auth.users[].name` | required | User name typed in the login form. A name alone is enough: the first password is invented and logged, then `web passwd` changes it. |
| `web.auth.users[].password_file` | | Optional: a file holding the hash printed by `snowth_my_net web --hash-password` (relative to `general.secrets_dir`), for a password managed outside the tool. |
| `web.auth.users[].password_env` | | The same hash, from an environment variable. Never both forms at once. |
| `web.auth.users[].role` | `admin` | What the account may do: `viewer` reads every page and file; `operator` also names MACs, imports names and uses the buttons of the Runs page; `admin` also manages SNMP connections and scans ports. |
| `web.actions` | `true` | The buttons of the Runs page that start a collect, a discovery, an export or a push. `false` removes them and refuses the requests. Without an account the buttons do not exist. |
| `web.nmap` | `false` | A port scan of one address from the interface: the IP of a device opens its scan page, with a profile to choose and the result kept. Needs an account and `web.actions`. Only what `discovery.allowed` permits and `discovery.exclude` spares is scanned. |
| `web.trusted_proxies` | `[]` | Networks of the reverse proxies allowed to state the reader's address in `X-Forwarded-For` (and `X-Forwarded-Proto`). Anyone else is ignored. `--trusted-proxy CIDR` overrides it for one run. |
| `web.auth.session_hours` | `12` | Idle time before a session ends; every request renews it. |
| `web.auth.session_max_hours` | `168` | Absolute cap since the login (7 days), whatever the activity. Sessions survive a restart (`web_sessions.json`, token hashes only). |

## `hooks`

External programs run after a command, for anything snowth_my_net does not do itself (notify, copy
files, feed another tool). See [extensions](extensions.md#hooks).

```yaml
hooks:
  after_export:
    - name: copy-to-share
      command: [/usr/local/bin/publish-inventory, "{devices}", "{nodes}"]
      timeout: 120
```

| Key | Default | Description |
|---|---|---|
| `hooks.after_collect` | `[]` | After `collect` and the collect stage of `run`. |
| `hooks.after_export` | `[]` | After `export` and the export stage of `run`. |
| `hooks.after_push` | `[]` | After `push` and the push stage of `run` (not after `--dry-run`). |
| `hooks.after_report` | `[]` | After each report written by `report run` (and after each failed one). |
| `hooks.after_collect[].name` | required | Unique within the event; shown in logs and `--json`. |
| `hooks.after_collect[].command` | required | Program and arguments as a **list**; never run through a shell. Placeholders `{event}`, `{status}`, `{run_id}`, `{output_dir}`, `{state_dir}`, `{summary}`; `{devices}`, `{nodes}`, `{links}`, `{snapshot}` after export and push; `{report}`, `{report_file}` after a report. `{{` and `}}` are literal braces. |
| `hooks.after_collect[].timeout` | `60` | Then the process group is terminated, and killed 5 s later. |
| `hooks.after_collect[].when` | `always` | `ok`: only when the stage succeeded; `failed`: only when it did not (`partial` or `failed`). |
| `hooks.after_collect[].env` | `{}` | Literal variables for the program (never secrets). |
| `hooks.after_collect[].pass_env` | `[]` | Variables copied from snowth_my_net's environment (e.g. `HTTPS_PROXY`). `check` warns when one is a secret used by the configuration. |

The other events take the same keys: `hooks.after_export[].name`, `hooks.after_export[].command`, `hooks.after_export[].timeout`, `hooks.after_export[].when`, `hooks.after_export[].env`, `hooks.after_export[].pass_env`, `hooks.after_push[].name`, `hooks.after_push[].command`, `hooks.after_push[].timeout`, `hooks.after_push[].when`, `hooks.after_push[].env`, `hooks.after_push[].pass_env`, `hooks.after_report[].name`, `hooks.after_report[].command`, `hooks.after_report[].timeout`, `hooks.after_report[].when`, `hooks.after_report[].env`, `hooks.after_report[].pass_env`.
