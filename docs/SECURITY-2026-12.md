# Security update, December 2026

Read this if you run any GW040-NS image up to v1.2.0, the v1.2.1 candidate, v1.3.0-rc3 or one of
the v1.3.0 test images.

## What to do now

1. Log in over SSH from the LAN and switch the web server off:

       /etc/init.d/uhttpd stop; /etc/init.d/uhttpd disable

   **v1.2.0 and older lose this at the next reboot**: on the W25N01KV they do not keep what is
   written to flash, and the web server is on again. Check after every reboot, or update.
2. Update: the security firmware (below), or on v1.2.1, v1.3.0-rc3 and the test images the two
   packages with their install script.

Do not run a plain `apk add uhttpd-*.apk`. The scripts of the package start the web server even if
it was switched off, and they do it before the second package is in place. The new program then
runs with the old plug-in in its memory, and in our test it died at the first request. The install
script avoids both and leaves the web server off.

The web server listens on all addresses. The WAN zone of the firewall refuses the connection, so by
default the hole is open to the LAN and Wi-Fi, not to the Internet. A guest in the LAN is enough.

## uhttpd: critical

| Advisory | Severity | What | Fixed in |
|---|---|---|---|
| GHSA-788h-w5m4-j5xv | critical | heap corruption in `list` of `/ubus`, code execution as root without a login | 2026.11.05~93b05e0b |
| GHSA-p2hf-3hpj-hfpc | high | request bodies that never arrive block LuCI and CGI | 2026.11.05~93b05e0b |
| GHSA-8m22-f4hp-hpp4 | low | over-read in `list` | 2026.10.19~ca796d7d |

All images named above have 2026.08.03~60f64bec.

## Other packages

Compared with the OpenWrt advisories and with the security commits of OpenWrt since the revision
these images are built from (9b95be917b28, 2 October 2026), up to 30 December 2026.

| Package | Was | Now | Problem | Reachable on this device |
|---|---|---|---|---|
| dropbear | 2026.94-r2 | 2026.95-r1 | CVE-2026-146431 (high): an ECDSA host key leaks through timing, about 1500 connections on 32-bit | SSH from the LAN, if there is an ECDSA host key |
| dnsmasq | 2.93-r3 | 2.93-r7 | CVE-2026-149676 (critical) and more than 20 other fixes | the critical one needs DNSSEC, which this build does not have; the others: DNS and DHCP |
| mbedtls | 3.6.7 | 3.6.8 | 20 CVEs, at least three of them rated critical | TLS of the web server and of `apk`; the critical ones are about client certificates, revocation lists and hardware AES, none of which is used here |
| openssl | 3.5.8-r3 | 3.5.10 | 26 CVEs up to critical | used by wpad only; most are about QUIC, CMS and DTLS |
| procd | -r1 | -r2 | GHSA-prm4-4v9v-r56r (high), GHSA-mj72-jhc6-x82j: root for a local service user | second step after a hole in dnsmasq or ntpd |
| rpcd | 2026.09.25 | 2026.10.04 | GHSA-r2w2-q7cw-cfp2 (high): a restricted login can take over other sessions | only with more than one LuCI user |
| odhcpd | -r2 | -r3 | GHSA-qpq7-cgh5-85q3 (high): crash and stack contents over DHCPv6 | only with DNR configured |
| busybox | -r3 | -r5 | CVE-2026-88833, CVE-2026-108119 (medium) | the DHCP client crashes on a bad packet |
| hostapd | -r3 | -r4 | w1.fi 2026-5, RADIUS Message-Authenticator | only with a RADIUS server. 2026-2, -3 and -4 were in already |
| usteer | 2026.05.19 | 2026.12.16 | GHSA-3367-p84m-h68p (medium) | from the LAN |
| libiwinfo | 2026.05.26 | 2026.12.16 | GHSA-43f3-wqwg-9588 (medium) | a Wi-Fi scan with more than 323 networks |
| ustream-ssl | -r1 | -r2 | GHSA-w2jm-pvcf-5gwp (medium) | `uclient-fetch` and `apk` over HTTPS |

Looked at and not changed:

- **Kernel 6.18.54.** 6.18.62 names three CVEs, all in Xen, which is not built here. Stable kernels
  fix far more than what gets a CVE in the commit message, so this is not a statement that 6.18.54 is
  free of holes. A new kernel needs its own round of tests for GPON, Wi-Fi and NAND.
- **musl, CVE-2026-107891 (high).** Regular expressions from an untrusted source. No service here takes
  one without a login. Needs a new toolchain.
- **zlib, CVE-2022-37434.** The old `inflate.c` of OpenWrt's ARM patches is only built for CPUs with
  NEON. This target is built without it and has the code of zlib 1.3.2.
- **odhcpd, GHSA-87q4-p8hw-cwp8 (low)**, **libubox, GHSA-r59q-rcp6-w5j2 (low).**
- prplMesh, the OMCI agent and the vendor-specific parts have no advisory service. No statement.

`scripts/check-security.sh` refuses to build an image with one of these packages in an older version.

## Web interface and the WAN

New installations get a firewall rule `No-Web-UI-From-WAN` on top of the zone policy, so opening the
WAN zone for something else does not open LuCI. Existing firewall settings are not touched. To bind
the web server to the LAN address alone:

    uci delete uhttpd.main.listen_http; uci delete uhttpd.main.listen_https
    uci add_list uhttpd.main.listen_http='192.168.1.1:80'
    uci add_list uhttpd.main.listen_https='192.168.1.1:443'
    uci commit uhttpd

Change the address here as well when the LAN gets another one. SSH does not depend on this.
