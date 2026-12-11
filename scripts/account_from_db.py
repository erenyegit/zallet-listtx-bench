"""Print the UUID of the single account with the given name from a wallet.db, read-only.
Exits with an error on zero or several matches. usage: account_from_db.py <wallet.db> <account name>"""
import sqlite3, sys, uuid

def lookup(conn, name):
    rows = conn.execute("SELECT uuid FROM accounts WHERE name = ?", (name,)).fetchall()
    if len(rows) != 1:
        raise SystemExit(f"expected exactly one account named {name!r}, found {len(rows)}")
    return str(uuid.UUID(bytes=rows[0][0]))

if __name__ == "__main__":
    print(lookup(sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True), sys.argv[2]))
