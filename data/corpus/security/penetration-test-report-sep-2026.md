---
doc_id: SEC-012
title: Penetration Test Report, September 2026
department: security
access_level: admin_only
version: 1
status: current
effective_date: 2026-10-02
owner: Security Governance
---
# Penetration Test Report, September 2026

## Scope
External test of the customer portal, the partner portal and the public API.

## Summary of findings
| Severity | Count |
|---|---|
| Critical | 2 |
| High | 5 |
| Medium | 11 |

## Critical findings
- PT-2026-014: SQL injection in the partner portal search page.
- PT-2026-017: publicly readable storage bucket containing support attachments.

Both critical findings were fixed within 5 days. The retest on 20 October 2026 passed.
