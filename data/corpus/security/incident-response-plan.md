---
doc_id: SEC-005
title: Incident Response Plan
department: security
access_level: department
version: 2
status: current
effective_date: 2026-01-01
owner: Security Operations
supersedes: SEC-013
---
# Incident Response Plan

## Purpose and audience
This plan tells the Security team how to run a security incident from the first report to closure. It is written for members of the Security team.

## Severity matrix
| Severity | Definition | First response | Update cadence |
|---|---|---|---|
| SEV1 | Active breach or customer data exposure | 15 minutes | Every 30 minutes |
| SEV2 | Major service or security control failure | 30 minutes | Every 2 hours |
| SEV3 | Contained issue with limited impact | 4 hours | Daily |
| SEV4 | Minor event or policy violation | 2 working days | On closure |

## Incident lifecycle
1. Detect and report: reports arrive through security@helixora.example, extension 9111 or automated alerts.
2. Triage: assign a severity within the first-response time for the highest plausible level.
3. Contain: stop the spread, for example by isolating a device or revoking a credential.
4. Eradicate and recover: remove the cause, restore services and confirm normal operation.
5. Review: hold a review and record what will change.

## Roles
Every incident has an Incident Commander, a Communications Lead and a Forensics Lead.
- The Incident Commander owns decisions and runs the incident call.
- The Communications Lead sends updates at the cadence in the severity matrix and keeps the incident log.
- The Forensics Lead collects and protects evidence.

## Communication
Open a dedicated incident channel and a video bridge. Post updates at the cadence in the severity matrix. For SEV1 and SEV2 incidents the Head of Security informs the executive team.

## Evidence handling
Only the Forensics Lead collects evidence. Preserve logs and disk images, avoid restarting affected systems unless containment requires it and record who handled each item and when.

## Notification
A confirmed personal data breach must be reported to the regulator within 72 hours. Legal decides when and how customers are told. Nobody may tell customers or the press about an incident before Legal approves the message.

## Post-incident review
Hold a blameless review within 5 working days of closing a SEV1 or SEV2 incident. Record actions with owners and due dates in the risk register.

## Contacts
The Security team can be reached at security@helixora.example or on extension 9111 at any time of day.
