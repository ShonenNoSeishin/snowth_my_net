-- The services the hosts run, as identified from the last port scans. One row per open port of
-- an address; `definition` is the rule that named it, "" for an open port no rule claims.
-- Kept across scans: `first_seen` says when it appeared, `last_seen` when a scan last found it
-- open, so that a service that disappears is shown as gone before it is forgotten.
CREATE TABLE services (
  address      TEXT NOT NULL,
  port         INTEGER NOT NULL,
  proto        TEXT NOT NULL,
  definition   TEXT NOT NULL,            -- rule id, "" when unclaimed
  name         TEXT NOT NULL,            -- what the rule calls it (or nmap's word)
  category     TEXT NOT NULL,            -- web, database, printer, …; "unknown" when unclaimed
  confidence   TEXT NOT NULL,            -- certain | high | medium | low | none
  product      TEXT NOT NULL DEFAULT '', -- what the port said about itself (nmap -sV)
  version      TEXT NOT NULL DEFAULT '',
  evidence     TEXT NOT NULL DEFAULT '', -- why the rule matched, in words
  first_seen   INTEGER NOT NULL,
  last_seen    INTEGER NOT NULL,
  PRIMARY KEY (address, port, proto)
);
CREATE INDEX services_last_seen ON services(last_seen);

-- What a person said about a service: its application. Apart from `services`, so that a scan
-- never erases it, and so that a service that comes back finds its label again.
CREATE TABLE service_labels (
  address      TEXT NOT NULL,
  port         INTEGER NOT NULL,
  proto        TEXT NOT NULL,
  application  TEXT NOT NULL,
  PRIMARY KEY (address, port, proto)
);

-- Dependencies between services, declared by hand (nothing on the wire proves one).
-- kind "path": members in order, each calls the next (proxy -> app -> database);
-- kind "hub": the first member is used by all the others (a database, a DNS server).
-- members: JSON list of "address:port/proto".
CREATE TABLE service_dependencies (
  id           INTEGER PRIMARY KEY,
  kind         TEXT NOT NULL CHECK (kind IN ('path', 'hub')),
  name         TEXT NOT NULL,
  members      TEXT NOT NULL,
  created_at   INTEGER NOT NULL
);
