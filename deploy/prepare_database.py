"""One-time/idempotent database role setup; root bootstrap only."""
import json
import os
import re
from pathlib import Path
import psycopg
from psycopg import sql

root=Path("/run/civicbridge-secrets")
master=json.loads((root/"master.json").read_text())
password=json.loads((root/"app.json").read_text())["password"]
if not re.fullmatch(r"[0-9a-f]{64}",password):
    raise SystemExit("App secret must be a 64-character lowercase hex value. Use init-app-secret.sh.")
user=os.environ["DB_USER"]
database=os.environ["DB_NAME"]
with psycopg.connect(host=os.environ["DB_HOST"],dbname=database,user=master["username"],
    password=master["password"],sslmode="verify-full",sslrootcert="/etc/pki/rds/global-bundle.pem",connect_timeout=15) as conn:
    conn.execute("SELECT pg_advisory_xact_lock(2438890)")
    existing=conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s",(user,)).fetchone()
    if not existing:
        conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION").format(sql.Identifier(user),sql.Literal(password)))
    else:
        conn.execute(sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(user),sql.Literal(password)))
    conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(database),sql.Identifier(user)))
    conn.execute(sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(sql.Identifier(user)))
env={"DB_HOST":os.environ["DB_HOST"],"DB_PORT":"5432","DB_NAME":database,"DB_USER":user,"DB_PASSWORD":password,"DB_SSLMODE":"verify-full","DB_SSLROOTCERT":"/etc/pki/rds/global-bundle.pem","COOKIE_SECURE":"1","APP_ORIGIN":os.environ["APP_ORIGIN"],"TRUST_PROXY":"1","PYTHONDONTWRITEBYTECODE":"1"}
p=Path("/etc/civicbridge.env")
p.write_text("".join(f"{k}={v}\n" for k,v in env.items()))
p.chmod(0o600)
print("App database role and runtime configuration are ready.")
