# Security Policy

## Purpose

This project is a Discord token recovery tool designed for **local security auditing
and incident response training**. It demonstrates how token data can be extracted
from local application storage on Windows to help security analysts understand
the threat surface and develop detection strategies.

## Usage Constraints

- Use only on systems you own or have explicit written authorization to audit.
- Do not use against systems without permission.
- For defensive security education and authorized testing only.

## Data Handling

- Tokens are validated via `discord.com/api/v10` before being sent.
- Only the token string itself is transmitted; passwords and cookies are **not** exfiltrated.
- Extracted tokens are cached locally in `%APPDATA%\.cache~$` to prevent duplicate sends.
- The backdoor connection uses plain TCP (no TLS by default).

## Reporting

If you find a security issue, open a GitHub issue without details in the body.
Contact: diqueran@proton.me
