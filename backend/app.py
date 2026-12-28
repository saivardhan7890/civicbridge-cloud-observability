import hashlib
import os
import re
import secrets
import time
import uuid
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, jsonify, request, g, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.exceptions import HTTPException
from .db import connect, init_db
from .metrics import register_metrics

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
CATEGORIES = ("Essentials", "Education", "Digital help", "Accessibility", "Community")
PRIORITIES = ("Flexible", "Soon")
COOKIE = "civicbridge_session"
SESSION_AGE = 60 * 60 * 12
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")

def uid():
    return str(uuid.uuid4())

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def fail(message, code=400):
    return jsonify(error=message), code

def body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}

def field(data, key, minimum=1, maximum=200):
    value = data.get(key)
    if not isinstance(value, str):
        raise ValueError(f"{key.replace('_',' ').title()} is required.")
    value = value.strip()
    if not minimum <= len(value) <= maximum:
        raise ValueError(f"{key.replace('_',' ').title()} must contain {minimum}–{maximum} characters.")
    return value

def identity(user):
    return {k: user[k] for k in ("id", "display_name", "email", "role")}

def rate_limit(kind, limit, seconds):
    bucket_id = digest(f"{kind}:{request.remote_addr}:{int(time.time()) // seconds}")
    with connect() as db:
        db.execute("DELETE FROM rate_limits WHERE expires_at < ?", (int(time.time()),))
        row = db.execute(
            "INSERT INTO rate_limits(bucket,hits,expires_at) VALUES(?,1,?) "
            "ON CONFLICT(bucket) DO UPDATE SET hits=rate_limits.hits+1 RETURNING hits",
            (bucket_id, int(time.time()) + seconds),
        ).fetchone()
    return row["hits"] <= limit

def audit(db, request_id, actor_id, action):
    db.execute("INSERT INTO audit VALUES(?,?,?,?,?)", (uid(), request_id, actor_id, action, now()))

def create_app():
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 32 * 1024
    secure = os.getenv("COOKIE_SECURE", "0") == "1"
    expected_origin = os.getenv("APP_ORIGIN", "").rstrip("/")
    if secure and not expected_origin.startswith("https://"):
        raise RuntimeError("Production COOKIE_SECURE=1 requires an HTTPS APP_ORIGIN.")
    if os.getenv("TRUST_PROXY") == "1":
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    app.logger.setLevel("INFO")
    dummy_hash = generate_password_hash(secrets.token_urlsafe(32))
    register_metrics(app, private_only=secure)

    @app.before_request
    def protection():
        if request.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS"):
            if request.headers.get("X-Civic-Request") != "1" or request.headers.get("Sec-Fetch-Site") == "cross-site":
                return fail("Request origin is not permitted.", 403)
            origin = request.headers.get("Origin")
            current = expected_origin or request.host_url.rstrip("/")
            if origin and origin.rstrip("/") != current:
                return fail("Request origin is not permitted.", 403)

    @app.after_request
    def security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if secure:
            resp.headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.errorhandler(ValueError)
    def validation_error(exc):
        return fail(str(exc))

    @app.errorhandler(HTTPException)
    def http_error(exc):
        return fail(exc.description, exc.code)

    @app.errorhandler(Exception)
    def server_error(exc):
        app.logger.exception("Unhandled request error")
        return fail("Something went wrong. Please try again later.", 500)

    def auth(admin=False):
        def deco(fn):
            @wraps(fn)
            def wrapped(*args, **kwargs):
                token = request.cookies.get(COOKIE, "")
                if not token or len(token) > 100:
                    return fail("Sign in to continue.", 401)
                with connect() as db:
                    user = db.execute("SELECT u.* FROM users u JOIN sessions s ON u.id=s.user_id "
                                      "WHERE s.token_hash=? AND s.expires_at>?", (digest(token), int(time.time()))).fetchone()
                if not user:
                    return fail("Your session has expired. Sign in again.", 401)
                g.user = dict(user)
                if admin and g.user["role"] != "admin":
                    return fail("Administrator access is required.", 403)
                return fn(*args, **kwargs)
            return wrapped
        return deco

    @app.get("/")
    def home():
        return send_from_directory(FRONTEND, "index.html")

    @app.get("/assets/<path:filename>")
    def assets(filename):
        if filename not in ("styles.css", "app.js"):
            return fail("Not found.", 404)
        return send_from_directory(FRONTEND, filename)

    @app.get("/api/health")
    def health():
        try:
            with connect() as db:
                db.execute("SELECT 1").fetchone()
                db.execute("SELECT id FROM users LIMIT 1").fetchone()
            return jsonify(status="ok")
        except Exception:
            return jsonify(status="unavailable"), 503

    @app.get("/api/stats")
    def stats():
        with connect() as db:
            rows = db.execute("SELECT status, COUNT(*) AS total FROM requests "
                              "WHERE status IN ('OPEN','CLAIMED','COMPLETED') GROUP BY status").fetchall()
        counts = {r["status"]: r["total"] for r in rows}
        return jsonify(open=counts.get("OPEN",0), in_progress=counts.get("CLAIMED",0), completed=counts.get("COMPLETED",0))

    @app.post("/api/register")
    def register():
        if not rate_limit("register", 8, 3600):
            return fail("Too many registration attempts. Try again later.", 429)
        data = body()
        email = field(data, "email", 5, 254).lower()
        display = field(data, "display_name", 2, 40)
        password = data.get("password")
        if not EMAIL_RE.fullmatch(email):
            return fail("Enter a valid email address.")
        if not isinstance(password, str) or not 12 <= len(password) <= 128:
            return fail("Use a password of 12–128 characters.")
        hashed = generate_password_hash(password)
        with connect() as db:
            res = db.execute("INSERT INTO users(id,email,display_name,password_hash,created_at) VALUES(?,?,?,?,?) "
                             "ON CONFLICT(email) DO NOTHING", (uid(),email,display,hashed,now()))
            if not res.rowcount:
                return fail("An account with that email already exists. Sign in instead.", 409)
        return jsonify(message="Account created. You can now sign in."), 201

    @app.post("/api/login")
    def login():
        if not rate_limit("login", 15, 900):
            return fail("Too many sign-in attempts. Try again later.", 429)
        data = body()
        email = field(data,"email",5,254).lower()
        password = data.get("password")
        if not isinstance(password,str) or len(password)>128 or not password:
            return fail("Invalid email or password.",401)
        with connect() as db:
            user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            valid_password = check_password_hash(user["password_hash"] if user else dummy_hash,password)
            if not user or not valid_password:
                return fail("Invalid email or password.",401)
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM sessions WHERE expires_at <= ?", (int(time.time()),))
            previous = request.cookies.get(COOKIE,"")
            if previous:
                db.execute("DELETE FROM sessions WHERE token_hash=?", (digest(previous),))
            db.execute("INSERT INTO sessions VALUES(?,?,?)",(digest(token),user["id"],int(time.time())+SESSION_AGE))
        resp = jsonify(user=identity(user))
        resp.set_cookie(COOKIE, token, max_age=SESSION_AGE, httponly=True, secure=secure, samesite="Lax", path="/")
        return resp

    @app.post("/api/logout")
    def logout():
        token = request.cookies.get(COOKIE,"")
        if token:
            with connect() as db:
                db.execute("DELETE FROM sessions WHERE token_hash=?",(digest(token),))
        resp = jsonify(message="Signed out.")
        resp.delete_cookie(COOKIE,path="/",secure=secure,httponly=True,samesite="Lax")
        return resp

    @app.get("/api/me")
    @auth()
    def me():
        return jsonify(user=identity(g.user))

    @app.get("/api/requests")
    @auth()
    def requests_list():
        view = request.args.get("view","board")
        sql = """SELECT r.*, u.display_name AS requester_name, v.display_name AS volunteer_name
                 FROM requests r JOIN users u ON r.owner_id=u.id
                 LEFT JOIN users v ON r.volunteer_id=v.id """
        if view=="board":
            sql += "WHERE r.status='OPEN' "
            params = ()
        elif view=="mine":
            sql += "WHERE r.owner_id=? OR r.volunteer_id=? "
            params = (g.user["id"],g.user["id"])
        elif view=="admin" and g.user["role"]=="admin":
            params = ()
            sql += "WHERE r.status IN ('PENDING','OPEN','CLAIMED','COMPLETED','REJECTED','CANCELLED') "
        else:
            return fail("View not permitted.",403)
        with connect() as db:
            ordering = "CASE WHEN r.status='PENDING' THEN 0 ELSE 1 END, " if view=="admin" else ""
            rows = db.execute(sql+"ORDER BY "+ordering+"r.created_at DESC LIMIT 100",params).fetchall()
        return jsonify(requests=[dict(row) for row in rows])

    @app.post("/api/requests")
    @auth()
    def new_request():
        if not rate_limit("create:"+g.user["id"], 12, 86400):
            return fail("Daily request limit reached.",429)
        data = body()
        title = field(data,"title",5,90)
        category = field(data,"category",1,30)
        area = field(data,"area",2,70)
        description = field(data,"description",15,800)
        priority = field(data,"priority",1,15)
        if category not in CATEGORIES or priority not in PRIORITIES:
            return fail("Select a valid category and timing.")
        rid, ts = uid(), now()
        with connect() as db:
            db.execute("INSERT INTO requests VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (rid,g.user["id"],None,title,category,area,description,priority,"PENDING",ts,ts))
            audit(db,rid,g.user["id"],"submitted")
        return jsonify(id=rid,status="PENDING",message="Submitted for administrator review."),201

    @app.post("/api/requests/<rid>/action")
    @auth()
    def transition(rid):
        action=body().get("action")
        user_id, admin = g.user["id"], g.user["role"]=="admin"
        with connect() as db:
            if action in ("approve","reject") and admin:
                status = "OPEN" if action=="approve" else "REJECTED"
                res=db.execute("UPDATE requests SET status=?,updated_at=? WHERE id=? AND status='PENDING'",
                               (status,now(),rid))
            elif action=="remove" and admin:
                status="CANCELLED"
                res=db.execute("UPDATE requests SET status='CANCELLED',updated_at=? WHERE id=? AND status IN ('OPEN','CLAIMED')",(now(),rid))
            elif action=="claim":
                status="CLAIMED"
                res=db.execute("UPDATE requests SET status='CLAIMED',volunteer_id=?,updated_at=? "
                               "WHERE id=? AND status='OPEN' AND owner_id<>?",(user_id,now(),rid,user_id))
            elif action=="release":
                status="OPEN"
                res=db.execute("UPDATE requests SET status='OPEN',volunteer_id=NULL,updated_at=? "
                               "WHERE id=? AND status='CLAIMED' AND volunteer_id=?",(now(),rid,user_id))
                if res.rowcount==1:
                    db.execute("DELETE FROM messages WHERE request_id=?",(rid,))
            elif action=="complete":
                status="COMPLETED"
                res=db.execute("UPDATE requests SET status='COMPLETED',updated_at=? "
                               "WHERE id=? AND status='CLAIMED' AND owner_id=?",(now(),rid,user_id))
            elif action=="cancel":
                status="CANCELLED"
                res=db.execute("UPDATE requests SET status='CANCELLED',updated_at=? "
                               "WHERE id=? AND owner_id=? AND status IN ('PENDING','OPEN','CLAIMED')",(now(),rid,user_id))
            else:
                return fail("Action is not permitted.",403)
            if res.rowcount!=1:
                return fail("This action is no longer available. Refresh the board.",409)
            audit(db,rid,user_id,action)
        return jsonify(status=status,message="Request updated.")

    @app.get("/api/requests/<rid>/timeline")
    @auth()
    def timeline(rid):
        with connect() as db:
            row=db.execute("SELECT owner_id,volunteer_id FROM requests WHERE id=?",(rid,)).fetchone()
            if not row or (g.user["role"]!="admin" and g.user["id"] not in (row["owner_id"],row["volunteer_id"])):
                return fail("This timeline is not available.",403)
            rows=db.execute("SELECT action,created_at FROM audit WHERE request_id=? ORDER BY created_at ASC,id ASC",(rid,)).fetchall()
        return jsonify(events=[dict(row) for row in rows])

    def participant(db,rid):
        suffix = " FOR UPDATE" if db.postgres else ""
        # BEGIN IMMEDIATE prevents a concurrent release/claim during local message insertion.
        if not db.postgres:
            db.execute("BEGIN IMMEDIATE" if request.method=="POST" else "BEGIN")
        return db.execute("SELECT * FROM requests WHERE id=? AND status IN ('CLAIMED','COMPLETED') "
                          "AND (owner_id=? OR volunteer_id=?)"+suffix,
                          (rid,g.user["id"],g.user["id"])).fetchone()

    @app.get("/api/requests/<rid>/messages")
    @auth()
    def messages(rid):
        with connect() as db:
            if not participant(db,rid):
                return fail("Only request participants can view this conversation.",403)
            rows=db.execute("SELECT m.id,m.body,m.created_at,m.sender_id,u.display_name FROM messages m "
                            "JOIN users u ON u.id=m.sender_id WHERE request_id=? ORDER BY m.created_at DESC LIMIT 100",(rid,)).fetchall()
        return jsonify(messages=[dict(row) for row in reversed(rows)])

    @app.post("/api/requests/<rid>/messages")
    @auth()
    def send_message(rid):
        if not rate_limit("message:"+g.user["id"],40,900):
            return fail("Too many messages. Try again later.",429)
        message=field(body(),"message",1,500)
        with connect() as db:
            row=participant(db,rid)
            if not row or row["status"]!="CLAIMED":
                return fail("This conversation is not available.",403)
            db.execute("INSERT INTO messages VALUES(?,?,?,?,?)",(uid(),rid,g.user["id"],message,now()))
        return jsonify(message="Message sent."),201

    return app

if __name__ == "__main__":
    init_db()
    create_app().run(host="127.0.0.1", port=int(os.getenv("PORT","5000")), debug=False)
