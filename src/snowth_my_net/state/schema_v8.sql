-- What runs where, as the systems that run it say (Docker, Podman, Proxmox VE): containers,
-- virtual machines, LXC containers and the nodes that hold them. One row per workload of a
-- source; `addresses` and `ports` are JSON lists. Kept like services: a workload the source no
-- longer lists keeps its last_seen, so that it is shown as gone before it is forgotten.
CREATE TABLE workloads (
  source       TEXT NOT NULL,            -- "docker:<name>" or "proxmox:<name>"
  id           TEXT NOT NULL,            -- the source's own id (container id, vmid…)
  kind         TEXT NOT NULL,            -- container | vm | lxc | node
  name         TEXT NOT NULL,
  host         TEXT NOT NULL DEFAULT '', -- the node or engine it runs on
  state        TEXT NOT NULL DEFAULT '', -- running | stopped | …
  image        TEXT NOT NULL DEFAULT '', -- container image, or the guest's OS type
  stack        TEXT NOT NULL DEFAULT '', -- Compose project, or Proxmox pool
  addresses    TEXT NOT NULL DEFAULT '[]',   -- [{"ip", "mac", "network"}]
  ports        TEXT NOT NULL DEFAULT '[]',   -- [{"port", "proto", "published"}]
  details      TEXT NOT NULL DEFAULT '{}',   -- cpus, memory… what the source says, small
  first_seen   INTEGER NOT NULL,
  last_seen    INTEGER NOT NULL,
  PRIMARY KEY (source, id)
);

-- Where a service row comes from: a port scan, or the system that runs it (an image name).
ALTER TABLE services ADD COLUMN source TEXT NOT NULL DEFAULT 'scan';
