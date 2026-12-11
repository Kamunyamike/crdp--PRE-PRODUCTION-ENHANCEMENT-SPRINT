"""Print the SHA-256 hash to use as ADMIN_PASSWORD_SHA256 in Streamlit Secrets.

Usage:  python scripts/hash_password.py
"""
import getpass
import hashlib

if __name__ == "__main__":
    pwd = getpass.getpass("Admin password: ")
    if len(pwd) < 12:
        raise SystemExit("Use at least 12 characters.")
    if pwd != getpass.getpass("Repeat: "):
        raise SystemExit("Passwords do not match.")
    print(hashlib.sha256(pwd.encode("utf-8")).hexdigest())
