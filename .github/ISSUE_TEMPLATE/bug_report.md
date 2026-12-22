---
name: Bug Report
about: Report a firmware, GPON/OMCI, Wi-Fi, or boot issue on VNPT iGate GW040-NS
title: "[Bug]: "
labels: bug
---

## Environment
- **Release / Commit:** (e.g. `v1.2.0-gw040ns`)
- **Hardware Revision:** (e.g. `GW040-NS V1`)
- **OLT / ISP (if GPON-related):** (e.g. `VNPT / Nokia ISAM / Huawei`)

## Description
A clear and concise description of the issue.

## Diagnostics

> [!WARNING]
> **Tuyệt đối không công khai thông tin nhạy cảm** trước khi dán log lên GitHub:
> - GPON Serial Number / SLID
> - Tài khoản / mật khẩu PPPoE
> - Địa chỉ MAC cá nhân / WPS PIN
> - Dữ liệu hiệu chuẩn Wi-Fi/quang (`reservearea`), `romfile`, hoặc bản dump MTD cá nhân

Please attach the sanitized output of:
```sh
gw040ns-validate
omcictl status | sed 's/serial:.*/serial: [REDACTED]/'
dmesg | tail -n 50
```
