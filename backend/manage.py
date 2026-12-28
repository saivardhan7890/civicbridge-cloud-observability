"""Operator-only CLI. Run in the configured application environment."""
import argparse
import os
from .app import uid, now, audit
from .db import connect, init_db
from werkzeug.security import generate_password_hash

def main():
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    p=sub.add_parser("promote");p.add_argument("email")
    sub.add_parser("seed")
    args=parser.parse_args()
    init_db()
    if args.command=="init":
        print("Database schema ready.")
    elif args.command=="promote":
        with connect() as db:
            result=db.execute("UPDATE users SET role='admin' WHERE email=?",(args.email.strip().lower(),))
            if result.rowcount!=1:
                raise SystemExit("Account not found; register it first.")
        print("Account promoted. Reload the application.")
    elif args.command=="seed":
        if os.getenv("DB_HOST"):
            raise SystemExit("Demo seed is SQLite-only.")
        examples=[
          ("Books for a neighborhood reading corner","Education","Community Library, fictional","Looking for volunteers to donate gently used school books for a small reading corner.","Flexible"),
          ("Help set up a senior's smartphone","Digital help","Westside, fictional","A patient volunteer is needed to explain basic smartphone settings and messaging.","Soon"),
          ("Share spare study stationery","Essentials","Riverside, fictional","A community group is collecting unused notebooks and stationery for learners.","Flexible"),
          ("Volunteer for a community cleanup","Community","North Park, fictional","Help coordinate a small neighborhood cleanup at a public park.","Flexible"),
        ]
        with connect() as db:
            for email,name,role in [("member@example.test","Demo Member","member"),("helper@example.test","Demo Helper","member"),("admin@example.test","Demo Admin","admin")]:
                db.execute("INSERT INTO users VALUES(?,?,?,?,?,?) ON CONFLICT(email) DO NOTHING",(uid(),email,name,generate_password_hash("LocalDemoOnly!123"),role,now()))
            owner=db.execute("SELECT id FROM users WHERE email=?",("member@example.test",)).fetchone()["id"]
            if not db.execute("SELECT id FROM requests WHERE owner_id=? LIMIT 1",(owner,)).fetchone():
                for title,cat,area,desc,priority in examples:
                    rid=uid();ts=now()
                    db.execute("INSERT INTO requests VALUES(?,?,?,?,?,?,?,?,?,?,?)",(rid,owner,None,title,cat,area,desc,priority,"OPEN",ts,ts))
                    audit(db,rid,owner,"demo seed")
        print("Local demo data ready. Password for all demo accounts: LocalDemoOnly!123")

if __name__=="__main__":
    main()
