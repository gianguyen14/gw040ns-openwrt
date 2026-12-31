#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""olt_sim.py of the twin with a service like that of a real provider: an 802.1p mapper between
the bridge and the GEM ports, so that the GEM port depends on the priority in the VLAN tag.
Priority 0 goes to GEM 257, 1 to 7 go to GEM 300. Give it to the hil_*.py tests as --olt.
usage: OLT_SIM=/path/to/olt_sim.py olt_mapper.py [arguments of olt_sim.py]"""
import os, struct, sys

sim = os.environ["OLT_SIM"]
sys.path.insert(0, os.path.dirname(os.path.abspath(sim)))
src = open(sim).read()
main = 'if __name__ == "__main__":'
assert src.count(main) == 1 and src.count("def build_hgu_omci_sequence(") == 1


def sequence(pdu, alloc_id=257, gem_id=257, vlan_id=226):
    """(name, message) in the order an OLT sends them; pdu is build_omci_baseline of olt_sim.py"""
    other, mapper, q = 300, 1, []

    def add(name, typ, cls, inst, body):
        q.append((name, pdu(len(q) + 1, typ, cls, inst, body)))
    add("MIB_RESET", 0x4f, 2, 0, b"")
    add("SET_TCONT", 0x48, 262, 0x8000, struct.pack("!HH", 0x8000, alloc_id))
    for g in (gem_id, other):
        add("CREATE_GEM_CTP", 0x44, 268, g, struct.pack("!HHBHHHH", g, 0x8000, 3, 0x8000, 0, 0, 0))
    add("CREATE_MAPPER", 0x44, 130, mapper, struct.pack("!H8HBBB", 0xffff, *[0xffff] * 8, 1, 0, 0))
    for g in (gem_id, other):       # interworking option 5: 802.1p mapper
        add("CREATE_GEM_IWTP", 0x44, 266, g, struct.pack("!HBHHH", g, 5, mapper, 0, 0))
    add("SET_MAPPER", 0x48, 130, mapper, struct.pack("!H8H", 0x7f80, gem_id, *[other] * 7))
    add("CREATE_MAC_BRIDGE", 0x44, 45, 1, b"\x00" * 16)
    add("CREATE_BP_VEIP", 0x44, 47, 1, struct.pack("!HBBH", 1, 1, 11, 0x0601))
    add("CREATE_BP_MAPPER", 0x44, 47, 2, struct.pack("!HBBH", 1, 2, 3, mapper))
    add("CREATE_VLAN_FILTER", 0x44, 84, 2, struct.pack("!H", vlan_id) + b"\x00" * 22 + bytes([0x10, 1]))
    return q


if __name__ == "__main__":
    head, tail = src.split(main)
    env = {"__name__": "__main__", "__file__": sim, "mapper_sequence": sequence}
    exec(compile(head + "build_hgu_omci_sequence = lambda **k: mapper_sequence(build_omci_baseline, **k)\n"
                 + main + tail, sim, "exec"), env)
