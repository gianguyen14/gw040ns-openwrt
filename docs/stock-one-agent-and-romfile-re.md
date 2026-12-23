# Stock `one_agent` & `romfile` Static Observations (Sanitized)

> [!NOTE]
> **Scope & Limitations:** Static string/header observations extracted from stock VNPT GW040-NS firmware (`ELF32 ARM` userland + `mtd1` `romfile` header; exact full firmware version unverified, partial `G040E5...` strings). These observations **do not** prove runtime behavior, transport security, or full feature parity on hardware. Contains **no** proprietary binaries, certificates, personal identifiers, or raw flash dumps.

## 1. `mtd1` (`romfile`) Header & CWMP String References

- **On-flash `mtd1` (`romfile`, 256 KiB):** First bytes match the gzip magic (`1f8b0800...`); full contents and runtime parsing beyond the header are not verified here.
- **CWMP-related `ctromfile.cfg` strings:** Static strings in `userfs/bin/tr69` (`%s aes encrypt romfile failed`, `/tmp/cwmp_upload_ctromfile.cfg`, `/tmp/ct_store_romfile.conf`) suggest AES-related handling may exist for CWMP-transferred `ctromfile.cfg` (**hypothesis — runtime behavior unverified**).

## 2. Stock `userfs/bin/one_agent` (`ELF32 ARM`, `187,448` bytes)

- **Observed role strings:** Contains VNPT OneLink / EasyMesh path strings (`/onelinkagent/files/`, `/var/run/one_agent.pid`, `/var/run/comm_ctrl_socket_server`).
- **Observed certificate/config paths:** References `/etc/https/one_cert.crt`, `/etc/https/one_key.key`, and `/etc/https/instruction_agent.json` (**presence of filenames does not confirm active mTLS usage at runtime**).
- **Mesh & subprocess strings:** References IEEE 1905.1 (`mac1905`, `/tmp/mesh_com_%d`) and helper paths (`/userfs/bin/vnptt_apac`, `/userfs/bin/vnptt_simple_fileserver`, `/userfs/bin/vnptt_tbas`).
- **Privileged string references:** Contains `agent_inst_load_firm` and `/usr/bin/prolinecmd xponpwd set %s` (runtime execution paths unverified).
- **OpenWrt alternative (unverified parity):** `prplmesh` + `usteer` offer open-source mesh/roaming functionality on OpenWrt, though full feature parity with stock `one_agent` is not verified here.
