"""Inventories read from the systems that know them: Docker or Podman, Proxmox VE.

Read only, with a credential of their own, and only what a map needs: what runs where, on which
addresses and ports. Each result is a workload of the state; nothing here polls a device.
"""
