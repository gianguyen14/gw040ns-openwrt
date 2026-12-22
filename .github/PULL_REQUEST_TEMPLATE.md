## Summary
Describe the changes in this Pull Request.

## Checklist
- [ ] `ci-verify.yml` checks pass (`test_secret_scan.sh`, `test_dt_bindings.py`, `test_gpon_safety.sh`, `test_shell_scripts.sh`, `test_upstream_series.sh`, `test_patch_series.sh`, `test_dts_compile.sh`, `test_hdr2_fit.py`, `test_bql_rcu_accounting.c`, and Markdown link check)
- [ ] Preserves Dual-Slot A/B read-only MTD protection (`bootloader`, `romfile`, `tclinux`, `reservearea`)
- [ ] No personal/sensitive data (GPON Serial, PPPoE credentials, MACs) or proprietary vendor firmware/binaries included
- [ ] Tested on GW040-NS hardware (`gw040ns-validate`) or marked as docs/CI-only
