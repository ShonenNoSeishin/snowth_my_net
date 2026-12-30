# Web interface

A small read-only page over the state: devices, nodes, links, runs, and the exported files.
It is served by Python's own HTTP server — no framework, no database of its own, no build step.

```bash
snowth_my_net web                     # http://127.0.0.1:8080
snowth_my_net web --bind 0.0.0.0 --port 9000
```

With Docker Compose it is the `web` service, reached through the `nginx` service that
terminates TLS in front of it:

```bash
docker compose up -d                  # https://<host>:8443 (http://<host>:8080 redirects there)
SNOWTH_HTTPS_PORT=9443 docker compose up -d
```

## What it shows

| Page | Content |
|---|---|
| Devices | the inventory, as `devices.csv`: name, IP, vendor, model, OS, type, last collect — plus every address that was polled and did not answer, in red, with the reason |
| Ports | one device at a time: every port with its state, speed, role, the MACs heard on it and the neighbour announced on it; without a device, the list of devices with how many of their ports are up |
| Nodes | MAC addresses and where they are, as `nodes.csv`; the name and the description are written straight in the table |
| SNMP | which addresses are polled, with which credential, and why one does not answer (an account and its password again) |
| Accounts | who may sign in and with which role; an admin creates, resets and removes accounts here (their password again) |
| Links | the physical links found through LLDP/CDP, as `links.csv` |
| Topology | the same links drawn: devices as boxes, links as lines, the best connected device on top; and three other views: the networks and who is in them, the applications and what calls what, the hosts and their guests. Each one downloads as a draw.io file |
| Features | every switch in one place, and the ranges the tool may talk to (an admin and their password again) |
| Services | the services the hosts run, from the last service scans: what each one is, its category, how sure (hover for why), the application you give it in the cell, first and last seen; views for the identified ones, the open ports no rule names, and the ones gone. Above the table, one line says when the scan runs and how the last one went; an admin has *Scan now* and, folded away, when it runs (never, daily, weekly, at what time) and how hard (discreet, normal, thorough), each with its estimated connections and duration and what it may set off |
| Containers & VMs | the containers, VMs, LXC containers and hosts the integrations list, with their addresses, ports, image and stack; an admin turns each integration on or off, reads it now, and adds one — for an https server, its certificate is shown to be compared and trusted ([integrations.md](integrations.md)) |
| Unreachable | what cannot be polled over SNMP, which neighbours are not polled, which nodes state no name — each with what was tried, why not, and what to try about it |
| Runs | the last 50 runs, their status and how many devices answered |
| Files | the exported files present in the output directory, to download one by one or all at once in `snowth-export.zip`; *Network summary* makes `report.html` now, in the page's language, to read, print or save |
| Documentation | the essentials in the interface itself, in its language: reading the Nodes table, local MACs, addresses that change, what the export carries, the limits. The full manuals are in `docs/` |

A MAC seen in several places takes several lines, each marked with its number of positions; the
IP column shows the elected address and then, in grey, the other addresses known for that MAC. In
Devices, '+n MAC' marks a device known by several addresses.

Times are shown in the time zone of the machine that serves the page (`TZ`, set in `.env`
for the Compose stack), and the footer says which one; hovering a time shows the UTC value that
is stored. Everything written — `nodes.csv`, `snapshot.json`, the logs — stays in UTC, because
that is what an importer and a log reader need.

Each page opens with **How to read this table**, a collapsed panel saying where every column
comes from: which MIB, which rule, and why a cell can be empty. The ☾/☀ button in the header switches between light and dark (the choice is kept by the browser,
otherwise the system one applies), and EN/FR changes the language.

Each table has a filter box (the `/` key focuses it) and sortable columns; the filter and the
sort happen in the browser, on the rows already sent. **Columns** chooses which ones to show,
dragging the right edge of a heading sets its width, and hovering a value that had to be cut
shows the whole of it. Those three are kept by the browser, per page, and nothing of them
reaches the state. The line under the title says when the
last collect ran and how it went. Clicking a MAC shows the same explanation as
`snowth_my_net explain`, in the interface's language.

## Ports and topology

**Ports** answers "what is plugged into this port?". Pick a device (or click one in Devices or
Links) and read its ports; a neighbour that is itself polled is a link to its own ports, so a
cable can be followed from switch to switch. The pills filter to the ports that are up, that have
a neighbour or that are uplinks; loopbacks and VLAN interfaces are folded away unless something
was heard on them. The number of MACs links to the Nodes page filtered on that port. Everything
comes from what the device itself reported: a neighbour is on a port because the device announced
it there, never because a MAC table suggests it.

**Topology** draws the Links table. The device with the most links is on top and each row is one
hop further away; a "top of the drawing" chooser re-roots it, and a link that closes a loop is
simply drawn. Drag the background to move, scroll or pinch to zoom, click a device for its
details and its neighbours, hover to light up its links (`⇄` shows every port name). `/` searches
a device, a port or an address; `0` fits the drawing, `Esc` closes the details. A dashed box is a
neighbour that is not polled; end hosts (phones, stations) are left out until you ask. Devices
that announced no link at all are in a block of their own under the drawing, so that a device
with LLDP switched off is seen as such. Its URL (`#d3`) keeps the selected device. The drawing
needs JavaScript; without it the Links table says the same thing.

Three more views draw boxes that hold cards, and are there without JavaScript too:

* **Networks**: a box is a network, as the interfaces of the devices state it, with the addresses
  in it; under its name, the devices that have a leg in it. A line joins the addresses of one
  device present in two networks. When no device gave a mask, the box is dashed and a /24 is
  assumed. The internal bridges of container engines are left out.
* **Applications**: a box is an application, the one typed on the Services page or else the
  Compose project of the container; what has none is together in a dashed box. An open port that
  no rule names is not drawn. **What calls what** is under the drawing: a *path* (each service
  calls the next) or a *hub* (all the others call the first). A dependency is never guessed: an
  operator states it, by clicking the services on the drawing in order or by choosing them in the
  lists. `snowth_my_net services depend` does the same in a terminal.
* **Hosts and guests**: a box is a server, its cards the containers and virtual machines on it; a
  dashed card is stopped.

A box shows 60 cards at most, those that are linked or named first, then how many are left.
**draw.io** downloads the view as a file for diagrams.net, to be moved and completed by hand.

In the terminal, the **Ports** tab of a device sheet is the same table and the **Topology** tab
is the network as a tree: each device under the one it was reached through, Enter opens it.

## Inventory, or memory

A MAC table keeps what it has learned for `nodes.retention_days` (30 days), so the Nodes page is
part inventory and part memory. Two pills above the table tell them apart:

| | |
|---|---|
| Seen at the last collect | what was still there the last time every device was polled |
| Everything, history included | the same, plus what the network no longer shows |
| Address changes often | MACs seen with `nodes.ip_churn_min` or more IPv4 addresses within `nodes.ip_churn_days`: the address moves (DHCP, several interfaces, proxy-ARP — the tool does not say which) |
| Without local MACs / Local MACs only | locally administered MACs (a phone's private address, but also containers, VMs and software interfaces: the tool cannot tell which) kept out or alone; they carry a "local MAC" badge and, alone, are sorted by port |

A rotated MAC is another node: nothing is merged on a guess, and two local MACs heard on one
port are a coincidence of place, not one device. `export.nodes.local_macs: skip` leaves them out
of `nodes.csv` and the map.

The reference is the last **full** collect — testing one address alone never makes the rest of
the network look gone. A line under the table says how many rows are memory.

To empty that memory and let the next collect fill it from what the network says today:

```bash
snowth_my_net node reset --yes
```

The devices, the links and the names given by hand stay; only the MAC and ARP observations go.
The same button is at the bottom of the SNMP page, folded away and behind the password.

## Naming a MAC

Six hundred rows say little until the ones that matter carry a name. Write it straight in the
first column of the Nodes page — `imprimante compta`, `poste de Julie`, `caméra hall` — and it
saves itself when you leave the cell or press `Enter`, without reloading the page, losing your
filter or your place in the list. `Escape` puts back what was there. The same field is on a
MAC's own page, and the filter box finds a name like anything else.

A **Description** column sits next to it, written the same way, for what a name cannot hold:
where it hangs, what it is for, whom to call.

The `DNS Name` column is a reverse lookup (`dns check IP` says which resolver answers and
whether a reverse zone holds that address). When no zone holds it, a host can still be asked its
own name — `dns probe IP` tries NetBIOS, LLMNR and mDNS, the way `nbtstat -A` and a scanner do.
That is a diagnostic, not a source: on a hardened fleet all three are silent, and a name a host
declares about itself is weaker evidence than one the network holds. A DHCP lease (MAC, address,
the name the client announced) is the reliable source for devices no DNS zone knows, and a name
given to a MAC survives the address changing.

```bash
snowth_my_net node name 00:11:22:33:44:55 "imprimante compta"
snowth_my_net node describe 00:11:22:33:44:55 "2e étage, local technique"
snowth_my_net node name 00:11:22:33:44:55        # empty: forget it
snowth_my_net node                               # everything given so far
```

**The name belongs to the MAC address, not to the row.** Positions move, addresses change, a
collect rewrites everything it read: the name stays. It is kept in `node_names.json` next to the
state, never in the database, so that a schema upgrade or a state thrown away keeps the names —
that file is the one to copy when you move an installation.

It reaches `snapshot.json` and `explain` too. It is left out of `nodes.csv` unless
`export.nodes.include_name: true`, so that whatever reads that file keeps finding the columns it
knows.

## Naming many MACs from a CSV

The **Import names from a CSV** link above the Nodes table opens `/import`, in three steps.

1. **Get the list.** The download is every node the network has shown, as `mac,name,ip,vendor`,
   with the name each one has now (empty when none). Only the first two columns are read back;
   the address and the vendor are there to help you fill the names in.
2. **Fill the name column** in a spreadsheet. You can also add MACs the network has not shown
   yet: the name is kept and the node carries it once a collect sees it (a name does not invent
   a node). A line with no name changes nothing, and `,` or `;` both work as the separator.
3. **Send it back.** Nothing is written yet: the page shows, line by line, what would be
   `added`, `updated` (with the name it had), `unchanged`, `skipped` (no name on the line) or
   an `error` (not a MAC, a name over 60 characters, a MAC already given on an earlier line).
   If it suits you, **Apply** writes the names in one atomic write, and the result page keeps
   the same table and offers the **log** as a CSV (`line`, `mac`, `name`, `before`, `result`,
   `detail`, and a last row of totals).

A bad line is skipped and the others still go through. An empty name never erases one: use
`node name MAC` for that. Lines starting with `#` and blank lines are ignored; a file holds at
most 5000 lines and 1 MiB. The file travels in the page between the steps, so nothing is
applied that was not shown. It follows the rules of naming by hand — the account when accounts
are configured — and writes `node_names.json` only.

## SNMP connections

The **SNMP** tab exists only when an account is configured, and it **asks for that password
again** before it opens — a session left on an unlocked screen is enough to read the inventory,
not to change what the tool talks to. The confirmation lasts fifteen minutes, a sign-out ends it,
and a wrong answer counts towards the same limiter as a login.

It lists every address that is polled: where it came from (a seed, a neighbour, a sweep, or a
hand), the credential chosen for it, the result of the last attempt and, when it failed, the
reason. From there you can add an address, remove one, pin one to a credential — or let the tool
try them all again — and test one, which runs a collect for that address alone.

The address field takes one address, several separated by commas or spaces, or a network up to
a /24 (`192.0.2.0/28` stands for its hosts): what lies outside `discovery.allowed` is left out
and named. With **collect them now** ticked, a collect of just those addresses starts at once,
so an audit sees them without waiting for the schedule. Removing an address, and emptying the
MAC and ARP memory, ask for a confirmation first.

**A community is never shown here**, and never leaves its file: the state holds the *name* of a
credential, never its value, and this page never sends one back.

**SNMP credentials**, further down, lists them and makes or changes one: a v2c community, or a
v3 user with its keys, and the ranges it is for. A field left empty keeps the secret there is.
The change applies from the next collect, without a restart. The configuration file is not
touched: what is set here is kept in the state directory (`snmp_credentials.json`, and one file
of mode 600 per secret in `snmp_secrets/`) and wins over the credential of the same name in the
configuration, until **Back to the configuration**. Using a credential on more ranges than now takes typing its secret again. A credential that
addresses are tied to by name cannot be removed. With `web.actions: false`, only the configuration file counts.

`web.actions: false` removes this tab as well as the buttons below.

## Features

One page holds every switch: the automatic collect and export, the push, following the
neighbours, the names (DNS, then NetBIOS, LLMNR and mDNS), the service scan, the port scan of one
address, and the way to the Docker and Proxmox integrations. Each line says what it does and what
others on the network may notice of it. A change applies from the next collect, export or scan:
no restart, and the configuration file is not touched. What was set here says so, and **Back to
the configuration file** forgets all of it. It is kept in `features.json`, in the state folder.

The page asks for the password again and exists for admins only, with `web.actions` on. With the
automatic collect off, `snowth_my_net health` answers OK: nothing is late when it was stopped on
purpose. The scheduled commands carry `--scheduled`, which makes them leave at once when their
switch is off; typed by hand without it, they always run. Push is the exception: off, nothing
leaves, whoever asks.

**Allowed ranges** can be changed there too, up to a /8 (IPv6: /32) each. An SNMP secret does not
follow: it keeps to the ranges it was typed for, or to those of the configuration file, until it
is typed again on the SNMP page. A session left open can therefore not send a community to an
address of its choice.

## Running something

The Runs page carries the buttons: **Collect**, **Discover**, **Export**, **Push** when a push
target is configured, and **Ask names** when `names.probe` lists a protocol — it asks every node
its own name at once, whatever the cache holds. The interface does not do the work itself — it starts the very
command you would have typed, as a separate process, and shows what it reported:

```
Last: Collect, done, 47 s — 12/13 devices, 1 error(s)
```

One at a time: while something runs the buttons are disabled and the page comes back on its own
every five seconds until it ends. The scheduler keeps its own pace; whoever gets the state lock
first makes the other wait, exactly as two shells would.

`web.actions: false` removes the buttons and refuses the requests, for an installation that
wants the interface strictly read-only. **With no account configured the buttons do not exist**:
the interface is read-only, and so are the names, the import and the scan. Declare an account
under `web.auth.users` to write.

## Scanning one address

With `web.nmap: true`, an account and the buttons on, the IP of a device in the Devices tab opens
its scan page, and so does the link at the top of a node's page. Pick a profile and press the
button:

| Profile | What it asks | Takes |
|---|---|---|
| quick | the 100 most common TCP ports | a few seconds |
| common | the 1000 most common TCP ports, and the version of each service | about a minute |
| all | the 65535 TCP ports and versions | many minutes |

In `quick` the service name is only the usual name of that port; `common` and `all` ask the
service itself, which is what makes a name or a version worth believing.

It is `nmap` run without privilege, a plain TCP connection to each port: it changes nothing on the
device and cannot guess the operating system. What it found is kept, one scan per address, and
shown on the same page with its date. A scan counts as the one job that may run, like a collect.

Only what `discovery.allowed` permits and `discovery.exclude` spares is scanned, and a name is
never accepted, only an address. For many addresses at once the page prints the command to paste
in a shell, which applies the same rules and keeps its results where this page shows them:

```bash
docker compose exec web snowth_my_net scan 198.51.100.0/24 --profile common
```

**A firewall or proxy in the path can answer for every address.** Without privilege, nmap decides
that a host is up by connecting to ports 80 and 443, so a device that accepts those connections
for everyone makes every address look up, with exactly those two ports open. When one same set
of open ports comes back from at least 5 addresses and from half of those that answered, a
network scan marks them `suspect` instead of `ok`, keeps the ports without presenting them as
the host's own, and says so. If you see it, scan from inside the segment or look at the device
in between. A single-address scan cannot make that comparison.

**The service scan** (Services tab) works differently, so that no known host is missed. Every
address the tool already saw alive over SNMP or in an ARP table is tried on every port, whether
or not it answers a ping: the usual ports, plus every port a service definition names. Only the
ports found open are then asked what they are. An address that comes only from a range must also
say something: accepting a connection is not enough, a firewall does that for a whole network.
The line above the table counts what answered, what stayed silent and what was left out.

A port scan can look like reconnaissance to an IPS: tell whoever runs it before you start.

## What it does not do

**It never changes what was collected.** Only names given by hand are written, and pressing a
button starts a command instead of doing the work in the server: the state lock, the SNMP
credentials, the device types set by hand and the report builder stay in the CLI and in the
terminal interface (`snowth_my_net tui`).

## Login

**In short, with Docker** (`config/snowth_my_net.yml` on the host):

1. Declare the first account — an admin — and restart the interface:

   ```yaml
   web:
     auth:
       users:
         - name: alice
   ```

   ```bash
   docker compose up -d --force-recreate web     # re-reads the configuration
   docker compose logs web | grep "sign in once"     # its one-time password
   ```

2. Sign in with that password at `https://<host>:8443`; the interface asks you to choose your own.
3. Every other account: the **Accounts** tab ([below](#the-accounts-page)) — no file to edit, no
   restart, a one-time password shown once on screen for you to hand over.

Password lost: `docker compose exec web snowth_my_net web passwd alice`.

The details follow. Without accounts there is no login, and the interface only listens on the loopback. Declaring a
name is all it takes — the password is not your business to produce:

```yaml
web:
  auth:
    session_hours: 12
    session_max_hours: 168
    users:
      - name: alice
```

At startup the interface sees an account without a password, invents one and prints it:

```
WARNING web user 'alice' has no password yet - sign in once with: k7m3-qp9x-4tvr
        (the interface then asks you to choose your own)
```

Sign in with it once; the interface then asks for a password of your own before showing
anything. Whoever reads that log already administers the machine, and nothing has to be pasted
anywhere. The invented password stays valid until it is used, so a restart does not change it.

To set or reset a password at any time, without editing a file:

```bash
snowth_my_net web passwd alice                         # asks twice, hidden
docker compose exec web snowth_my_net web passwd alice # the same, in the running container
```

The passwords live in `web_accounts.json`, next to the state (mode 0600), and hold scrypt
hashes, never a password. Deleting that file forgets every password: the next start invents new
ones and logs them. The file is re-read at every sign-in, so `web passwd` reaches a running
interface without a restart, and the sessions open on that account are closed.

* The session is an opaque token in a cookie (`HttpOnly`, `SameSite=Strict`, and `Secure` when
  the request arrived through a TLS proxy). It ends after `session_hours` without a
  request (use renews it) and at the latest `session_max_hours` after the login. The state
  directory keeps a hash of each token in `web_sessions.json` (mode 0600), so a restart or a
  redeploy signs nobody out, unless the account is gone or its password changed meanwhile
  (`web passwd`, even while the interface runs): those sessions are closed at their next request, and a file that cannot be
  written is removed so that a closed session never comes back. The log says why a cookie was refused: `idle`, `cap`, `closed` or
  `unknown` (issued before the file existed).
* Several interface processes may share one state directory (two containers behind one proxy): `web_sessions.json` is the truth, changed under a file lock (`web_sessions.json.lock`) and read again before each change, so a login, a logout or a `web passwd` in one is seen by the others at their next request. The failure counter above is per process: with N processes an address gets N times five attempts. The log's refusal reason is per process too (`closed` stands for a session another process ended).
* After five failures an address waits a minute, right password or not; failures are logged with
  the address and their reason — `no such account` or `wrong password` — while the page itself
  stays vague on purpose.
* `/healthz` and the page's own stylesheet stay open, so that a probe needs no account.
* `check` warns when `web.bind` is not the loopback and no account is configured.
* A password must be at least 8 characters; the interface refuses shorter ones.
* Changing a password in the browser asks for the current one first — a session left open on
  an unlocked screen is not enough to take the account over — and wrong answers count towards
  the same limiter as a login. `web passwd`, in a shell on the machine, does not ask: it is
  the way back in when the password is lost.

### A password managed elsewhere

When a configuration must hold everything (an image built by a pipeline, a secret from a vault),
an account can point at a hash instead. It is then read-only for the interface, and
`web passwd` refuses to touch it:

```bash
snowth_my_net web --hash-password > /etc/snowth_my_net/secrets/web_alice
chmod 600 /etc/snowth_my_net/secrets/web_alice
```

```yaml
      - name: alice
        password_file: web_alice      # relative to general.secrets_dir; password_env works too
```

That file must hold the one `scrypt$…` line and nothing else. A line cut in two by a copy from a
terminal, or the command's prompts pasted along with it, is refused **at startup**, naming the
account: the interface never falls back to serving without a login.

### Roles

Each account has a `role`, `admin` unless the configuration says otherwise:

| Role | May |
|---|---|
| `viewer` | read every page, download the exported files, change their own password |
| `operator` | the same, and name MACs, import names, use the buttons of the Runs page |
| `admin` | the same, and the SNMP page, the port scan and the Accounts page |

```yaml
      - name: bob
        role: viewer
```

A page the role does not reach answers 403 and says which role the account has; its link is not
shown. The header shows who is signed in and with which role. An account made on the Accounts
page gets its role there.

### The Accounts page

An admin sees an **Accounts** tab. Like the SNMP page it asks for the password again, for fifteen
minutes. It lists every account with its role, where it is declared and whether its password is
still a one-time one.

* **Create**: a name (letters, digits, `.` `_` `@` `-`) and a role. The page shows a one-time
  password **once** — it is stored as a hash only, and appears in no log. The person signs in
  with it and must choose their own before seeing anything.
* **New password**: replaces the password of an account with a one-time one and closes its
  sessions — for a forgotten password. Not for an account whose hash comes from a file.
* **Role** and **Remove**: for the accounts made on this page. A role applies from the next
  request; a removal closes the sessions at once. An account declared in the configuration
  keeps the role written there and is changed or removed there.
* Nobody changes their own account here, so an admin cannot lock themselves out; their own
  password is the **Password** link.
* Accounts made here live in `web_accounts.json` with their role. They count only while the
  configuration declares at least one account: with none, there is no login at all and they
  are ignored. Each change is logged with the admin who made it, never with a password.
  `web passwd` reaches them too.

## Configuration

```yaml
web:
  bind: 127.0.0.1        # 0.0.0.0 only behind a reverse proxy, or with accounts
  port: 8080
  node_limit: 2000       # rows sent to the browser on the Nodes page
```

The Nodes page sends at most `node_limit` rows and says so when it truncates; the exported
`nodes.csv` always holds everything. `--bind` and `--port` override the file for one run.

## Security

* **Login optional, loopback by default.** Without `web.auth.users` there is no login at all,
  which is only safe on `127.0.0.1`. Over a network, add accounts *and* TLS: the login form and
  the session cookie travel in clear over plain HTTP, so put a TLS reverse proxy in front.
* **No secret is ever rendered**: the state holds credential names, never their values.
* Answers carry `X-Content-Type-Options: nosniff`, a `Content-Security-Policy` that allows only
  the page's own stylesheet and script, and `Referrer-Policy: same-origin`. There is no form,
  no cookie, no external resource, no telemetry.
* Downloads are limited to the known exported file names (`devices.csv`, `nodes.csv`,
  `links.csv`, `snapshot.json`, `map.html`, `map.dot`, `map.mmd`): no path from a request ever
  reaches the file system.
* **Writes must come from this site.** A POST carrying an `Origin` other than the page's own host,
  or `Sec-Fetch-Site: cross-site`, is refused with 403, so a page open in another tab cannot start
  a job or rename a node; with no account every write is refused anyway (404). On a loopback
  listener the `Host` header must also be a loopback name (`localhost`, `127.0.0.1`, `::1`),
  which stops a DNS-rebinding page.
* **Failed logins are counted before they are checked**, so a burst of parallel guesses cannot
  pass the lockout together. Changing a password closes the account's other sessions.
* **The SNMP page stays inside discovery.** It refuses `add`, `test` and a credential pin for an
  address outside `discovery.allowed` or inside `discovery.exclude`, and a pinned credential is
  still only sent where its `scope` says. For anything else use `snowth_my_net device add` from a
  shell.
* **The first password is printed on the console of the process, never in the log**, and
  `general.log_file` is created with mode 0640.

## Keep it running (host install)

```ini
# /etc/systemd/system/snowth-web.service
[Unit]
Description=snowth_my_net web interface (read-only)
Wants=network-online.target
After=network-online.target

[Service]
User=snowth
Group=snowth
ExecStart=/usr/local/bin/snowth_my_net --config /etc/snowth_my_net/config.yml web
Restart=on-failure
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
ReadWritePaths=/var/lib/snowth_my_net
CapabilityBoundingSet=
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
SystemCallArchitectures=native

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now snowth-web.service
```

The state directory is writable because SQLite needs it even to read (`-shm`, `-wal`); the
interface itself never writes.

## The TLS front

The Compose stack answers on `https://<host>:8443`, and redirects `http://<host>:8080` there.
Both ports are `.env` matters (`SNOWTH_HTTPS_PORT`, `SNOWTH_HTTP_PORT`), and the interface
itself is published nowhere: the proxy is the only way in. `SNOWTH_BIND=127.0.0.1` publishes
both ports on the loopback only, for a laptop plugged into someone else's network.

The proxy container runs read-only, with only the capabilities the nginx master needs
(`CHOWN`, `SETUID`, `SETGID`, `NET_BIND_SERVICE`), TLS 1.2 and 1.3 with forward-secret AEAD
suites only. Its image follows one nginx release line: `docker compose build --pull nginx` takes
the fixes of that line.

The certificate is **self-signed**, generated on the first start and kept in the `certs_web`
volume. Say who it is for before that first start, so that it at least matches the address
people type:

```bash
SNOWTH_TLS_HOSTS=inventory.example.net,192.0.2.10,localhost,127.0.0.1
```

Be honest about what it buys: it hides the password and the session cookie from anyone
listening on the network, and browsers will warn on every visit because nothing vouches for it.
To get rid of the warning, replace `server.crt` and `server.key` in that volume with a
certificate signed by your own CA, or by Let's Encrypt — nginx reads the same two paths:

```bash
docker compose cp your.crt nginx:/etc/nginx/certs/server.crt
docker compose cp your.key nginx:/etc/nginx/certs/server.key
docker compose restart nginx
```

### The reader's own address

The interface would otherwise see every request come from the proxy: one address in the log for
everybody, and five wrong passwords locking everybody out. So the `web` service is started with
`--trusted-proxy 172.16.0.0/12` (where Docker puts its bridge networks), and the front states
the address it is talking to in `X-Forwarded-For`. A header from anyone else is ignored — the
same key is what stops a reader from inventing an address to dodge the limiter. The
configuration key is `web.trusted_proxies`. Only the entry the connected proxy wrote is believed;
behind a chain of proxies, list the inner ones by their exact address (`10.0.0.2/32`): a range
also holds readers, who must not be skipped as if they were proxies.

### Your own proxy instead

The pages use absolute links from the root (`/nodes`, `/static/style.css`), so serve the
interface at the root of a host name rather than under a sub-path, and pass
`X-Forwarded-Proto: https` so that the session cookie is marked `Secure`:

```nginx
server {
    server_name inventory.example.com;
    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto https;
    }
}
```

`GET /healthz` answers `ok` in plain text, for a probe or a monitoring check.
