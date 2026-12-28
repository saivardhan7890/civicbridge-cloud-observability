import os
from concurrent.futures import ThreadPoolExecutor
import pytest
from backend.app import create_app
from backend.db import init_db, connect

HEADERS={"X-Civic-Request":"1"}
PW="CivicBridgeTest!23"

@pytest.fixture
def app(tmp_path,monkeypatch):
    if os.environ.get("CIVICBRIDGE_TEST_POSTGRES")=="1":
        assert os.environ["DB_HOST"] in ("localhost","127.0.0.1")
        assert os.environ["DB_NAME"]=="civicbridge_test"
        with connect() as db:
            db.execute("DROP TABLE IF EXISTS audit,messages,requests,rate_limits,sessions,users CASCADE")
    else:
        monkeypatch.delenv("DB_HOST",raising=False)
        monkeypatch.setenv("SQLITE_PATH",str(tmp_path/"civicbridge.db"))
    monkeypatch.setenv("COOKIE_SECURE","0")
    monkeypatch.delenv("APP_ORIGIN",raising=False)
    monkeypatch.delenv("TRUST_PROXY",raising=False)
    init_db()
    app=create_app()
    app.config.update(TESTING=True)
    return app

def post(c,path,data=None,headers=HEADERS):
    return c.post("/api"+path,json=data or {},headers=headers)

def register(c,email,nickname="Test Member",password=PW):
    return post(c,"/register",{"email":email,"display_name":nickname,"password":password})

def login(c,email,password=PW):
    return post(c,"/login",{"email":email,"password":password})

def make_user(app,email,admin=False):
    c=app.test_client()
    assert register(c,email).status_code==201
    assert login(c,email).status_code==200
    if admin:
        with connect() as db: db.execute("UPDATE users SET role='admin' WHERE email=?",(email,))
    return c

def request_help(c,title="Help with books"):
    result=post(c,"/requests",{"title":title,"category":"Education","area":"Demo locality","priority":"Flexible","description":"We need gently used school books for neighborhood students."})
    assert result.status_code==201,result.get_json()
    return result.get_json()["id"]

def act(c,rid,action):
    return post(c,f"/requests/{rid}/action",{"action":action})

def test_health_frontend_and_public_stats(app):
    c=app.test_client()
    assert c.get("/").status_code==200
    assert c.get("/assets/app.js").status_code==200
    assert c.get("/assets/../backend/app.py").status_code==404
    assert c.get("/api/health").get_json()=={"status":"ok"}
    assert c.get("/api/stats").get_json()=={"open":0,"in_progress":0,"completed":0}
    assert c.get("/api/requests").status_code==401
    assert c.get("/").headers["X-Frame-Options"]=="DENY"

def test_auth_validation_hash_and_logout(app):
    c=app.test_client()
    assert register(c,"user@example.test",password="short").status_code==400
    assert register(c,"bad-email").status_code==400
    assert register(c,"user@example.test").status_code==201
    assert register(c,"USER@example.test").status_code==409
    assert login(c,"user@example.test","wrong").status_code==401
    result=login(c,"user@example.test")
    assert result.status_code==200
    assert "HttpOnly" in result.headers["Set-Cookie"]
    assert "SameSite=Lax" in result.headers["Set-Cookie"]
    assert result.get_json()["user"]["role"]=="member"
    with connect() as db:
        assert PW not in db.execute("SELECT password_hash FROM users").fetchone()["password_hash"]
        assert len(db.execute("SELECT token_hash FROM sessions").fetchone()["token_hash"])==64
    assert c.get("/api/me").status_code==200
    assert post(c,"/logout").status_code==200
    assert c.get("/api/me").status_code==401

def test_full_moderation_claim_completion_and_privacy(app):
    member=make_user(app,"member@example.test")
    helper=make_user(app,"helper@example.test")
    admin=make_user(app,"admin@example.test",True)
    outsider=make_user(app,"outsider@example.test")
    rid=request_help(member)
    assert helper.get("/api/requests").get_json()["requests"]==[]
    assert member.get("/api/requests?view=admin").status_code==403
    assert admin.get("/api/requests?view=admin").get_json()["requests"][0]["id"]==rid
    assert act(member,rid,"approve").status_code==403
    assert act(admin,rid,"approve").status_code==200
    board=helper.get("/api/requests").get_json()["requests"]
    assert board[0]["id"]==rid and "email" not in board[0]
    assert act(member,rid,"claim").status_code==409
    assert act(helper,rid,"claim").status_code==200
    assert act(outsider,rid,"claim").status_code==409
    assert post(helper,f"/requests/{rid}/messages",{"message":"Can we arrange a public meeting?"}).status_code==201
    assert member.get(f"/api/requests/{rid}/messages").get_json()["messages"][0]["body"]=="Can we arrange a public meeting?"
    assert outsider.get(f"/api/requests/{rid}/messages").status_code==403
    assert admin.get(f"/api/requests/{rid}/messages").status_code==403
    assert act(helper,rid,"complete").status_code==409
    assert act(member,rid,"complete").status_code==200
    assert post(helper,f"/requests/{rid}/messages",{"message":"New message"}).status_code==403
    assert member.get("/api/stats").get_json()["completed"]==1
    with connect() as db:
        assert db.execute("SELECT COUNT(*) AS n FROM audit WHERE request_id=?",(rid,)).fetchone()["n"]==4

def test_release_reassignment_message_privacy(app):
    member=make_user(app,"a@example.test")
    helper=make_user(app,"b@example.test")
    next_helper=make_user(app,"c@example.test")
    admin=make_user(app,"d@example.test",True)
    rid=request_help(member)
    assert act(admin,rid,"approve").status_code==200
    assert act(helper,rid,"claim").status_code==200
    assert post(helper,f"/requests/{rid}/messages",{"message":"Private note"}).status_code==201
    assert act(helper,rid,"release").status_code==200
    assert act(next_helper,rid,"claim").status_code==200
    assert next_helper.get(f"/api/requests/{rid}/messages").get_json()["messages"]==[]
    assert helper.get(f"/api/requests/{rid}/messages").status_code==403

def test_rejection_and_cancellation(app):
    member=make_user(app,"a@example.test")
    admin=make_user(app,"b@example.test",True)
    rid=request_help(member)
    assert act(admin,rid,"reject").get_json()["status"]=="REJECTED"
    assert act(admin,rid,"approve").status_code==409
    rid2=request_help(member,"Cancel my request")
    assert act(member,rid2,"cancel").get_json()["status"]=="CANCELLED"
    assert act(admin,rid2,"approve").status_code==409
    assert len(member.get("/api/requests?view=mine").get_json()["requests"])==2

def test_cross_site_rejected(app):
    c=app.test_client()
    assert post(c,"/register",{"email":"u@example.test"},headers={}).status_code==403
    assert post(c,"/register",headers={**HEADERS,"Origin":"https://malicious.example"}).status_code==403
    assert post(c,"/register",headers={**HEADERS,"Sec-Fetch-Site":"cross-site"}).status_code==403

def test_concurrent_claim_is_atomic(app):
    member=make_user(app,"owner@example.test")
    admin=make_user(app,"admin@example.test",True)
    first=make_user(app,"first@example.test")
    second=make_user(app,"second@example.test")
    rid=request_help(member)
    assert act(admin,rid,"approve").status_code==200
    with ThreadPoolExecutor(max_workers=2) as pool:
        a=pool.submit(act,first,rid,"claim")
        b=pool.submit(act,second,rid,"claim")
        assert sorted([a.result().status_code,b.result().status_code])==[200,409]

def test_login_throttle(app):
    c=app.test_client()
    for _ in range(15):
        assert login(c,"nobody@example.test","wrong").status_code==401
    assert login(c,"nobody@example.test","wrong").status_code==429

def test_input_limits(app):
    c=make_user(app,"user@example.test")
    assert post(c,"/requests",{"title":"abc"}).status_code==400
    assert post(c,"/requests",{"title":"Long enough","category":"Unknown","area":"Demo","priority":"Flexible","description":"This description is definitely long enough."}).status_code==400
    assert c.post("/api/register",data="x"*40000,content_type="application/json",headers=HEADERS).status_code==413

def test_timeline_and_admin_removal(app):
    owner=make_user(app,"owner@example.test")
    helper=make_user(app,"helper@example.test")
    admin=make_user(app,"admin@example.test",True)
    rid=request_help(owner)
    assert act(admin,rid,"approve").status_code==200
    assert helper.get(f"/api/requests/{rid}/timeline").status_code==403
    assert [x["action"] for x in owner.get(f"/api/requests/{rid}/timeline").get_json()["events"]]==["submitted","approve"]
    assert act(helper,rid,"remove").status_code==403
    assert act(admin,rid,"remove").status_code==200
    assert helper.get("/api/requests").get_json()["requests"]==[]


def test_metrics_labels_are_bounded_and_do_not_expose_private_input(app):
    c=app.test_client()
    c.get("/api/health")
    c.get("/does-not-exist?private_email=secret@example.test")
    res=c.get("/metrics")
    assert res.status_code == 200
    text=res.get_data(as_text=True)
    assert "civicbridge_http_requests_total" in text
    assert 'route="/api/health"' in text
    assert 'route="unmatched"' in text
    assert "civicbridge_http_request_duration_seconds_bucket" in text
    assert "secret@example.test" not in text and "does-not-exist" not in text

def test_production_metrics_requires_internal_proxy_marker(app,monkeypatch):
    monkeypatch.setenv("COOKIE_SECURE","1")
    monkeypatch.setenv("APP_ORIGIN","https://example.test")
    monkeypatch.setenv("TRUST_PROXY","1")
    production=create_app()
    c=production.test_client()
    assert c.get("/metrics").status_code == 404
    assert c.get("/metrics",headers={"X-Civic-Metrics":"1","X-Forwarded-For":"192.0.2.10"}).status_code == 404
    assert c.get("/metrics",headers={"X-Civic-Metrics":"1","X-Forwarded-For":"127.0.0.1"}).status_code == 200


def test_metrics_aggregate_multiple_workers(tmp_path,monkeypatch):
    import subprocess,sys
    mp=tmp_path/"metrics";mp.mkdir()
    env=dict(os.environ, PROMETHEUS_MULTIPROC_DIR=str(mp), COOKIE_SECURE="0")
    code="from backend.app import create_app; c=create_app().test_client(); assert c.get('/').status_code==200"
    for i in range(2):
        subprocess.run([sys.executable,"-c",code],env=env,check=True)
    result=subprocess.check_output([sys.executable,"-c","from backend.app import create_app; print(create_app().test_client().get('/metrics').get_data(as_text=True))"],env=env,text=True)
    assert 'civicbridge_http_requests_total{method="GET",route="/",status="200"} 2.0' in result
