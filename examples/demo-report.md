# Verified Document Review

**Target:** `target-vendor-memo`

## Premise

This memo records the security controls the vendor represented in 2025.

## Material facts

| # | Label | Target value |
|---|---|---|
| 1 | audit log retention | 180 days |
| 2 | encryption at rest | AES-128 |
| 3 | penetration test frequency | annual |
| 4 | security incident notification | 72 hours |

## Retrieved context

| # | Document | Section | Score |
|---|---|---|---|
| 1 | `ref-security-policy-2026` | Testing | 0.0318 |
| 2 | `ref-notification-guidance` | Evidence | 0.0318 |
| 3 | `ref-security-policy-2026` | Encryption | 0.0317 |
| 4 | `ref-notification-guidance` | Notification clock | 0.0315 |

## Findings

| # | Kind | Claim | Source | Quote | Quote check | Status |
|---|---|---|---|---|---|---|
| 1 | outdated | audit log retention: target says 180 days; source says 365 days | `ref-security-policy-2026` | Vendors must retain audit logs for 365 days. | verbatim | publish |
| 2 | false | encryption at rest: target says AES-128; source says AES-256 | `ref-security-policy-2026` | This policy corrects the earlier memo: data at rest must use AES-256 encryption. | verbatim | publish |
| 3 | outdated | penetration test frequency: target says annual; source says twice per year | `ref-security-policy-2026` | Vendors must complete a penetration test twice per year. | verbatim | publish |
| 4 | outdated | security incident notification: target says 72 hours; source says 24 hours | `ref-security-policy-2026` | Security incidents must be reported within 24 hours. | verbatim | publish |
| 5 | false | [negative control] audit log retention: target says 180 days; source says 999 days | `ref-security-policy-2026` | Vendors must retain audit logs for 999 days. | no | reject |

## Summary

- Proposed annotations: **5**
- Publishable (verbatim quote in the named source): **4**
- Rejected or unchecked: **1**

A claim is publishable only when its quote is found verbatim in the document it names. A rejected row is kept in the report so the failure is inspectable.
