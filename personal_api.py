"""Additive personal account API. SQLite is outside the static directory."""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
import unicodedata
from contextlib import contextmanager
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
DB = Path(os.environ.get('GHICHU_DB', str(ROOT / 'data' / 'personal.sqlite3')))
MAX_BODY = 25 * 1024 * 1024
SESSION_AGE = 30 * 86400
ID = re.compile(r'^[A-Za-z0-9_-]{1,100}$')
FAMILY = re.compile(r'^[a-z0-9_-]{6,64}$')
MEDIA = re.compile(r'^data:(?:image/(?:png|jpeg|gif|webp|bmp|avif)|video/[a-zA-Z0-9.+-]+);base64,[A-Za-z0-9+/=\r\n]*$')

class APIError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message

@contextmanager
def db_open():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(DB), timeout=15)
    c.row_factory = sqlite3.Row
    try:
        c.execute('PRAGMA foreign_keys=ON')
        c.execute('PRAGMA busy_timeout=15000')
        c.executescript('''
        CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, username TEXT UNIQUE, salt BLOB, password BLOB, google_sub TEXT UNIQUE, created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS personal_data(user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, revision INTEGER NOT NULL, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS google_nonce(token TEXT PRIMARY KEY, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS auth_limits(bucket TEXT PRIMARY KEY, hits INTEGER NOT NULL, expires INTEGER NOT NULL);
        ''')
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()

def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()

def password_hash(pw, salt):
    return hashlib.pbkdf2_hmac('sha256', pw.encode(), salt, 600000)

def credentials(body):
    name, pw = body.get('username'), body.get('password')
    if not isinstance(name, str) or not isinstance(pw, str):
        raise APIError(400, 'Thiếu tên đăng nhập hoặc mật khẩu.')
    name = unicodedata.normalize('NFC', name.strip().lower())
    if not 3 <= len(name) <= 30 or not all(c.isalpha() or c.isascii() and (c.isdigit() or c in '._-') for c in name):
        raise APIError(400, 'Tên đăng nhập phải có 3–30 ký tự hợp lệ.')
    if not 6 <= len(pw) <= 256:
        raise APIError(400, 'Mật khẩu phải có 6–256 ký tự.')
    return name, pw

def cookie_value(raw, key):
    try:
        jar = SimpleCookie(); jar.load(raw or '')
        return jar[key].value if key in jar else ''
    except Exception:
        return ''

def cookie(name, value, age, secure):
    return ('Set-Cookie', f'{name}={value}; Path=/; Max-Age={age}; HttpOnly; SameSite=Lax' + ('; Secure' if secure else ''))

def user_for(c, token):
    if not token: return None
    return c.execute('SELECT u.* FROM users u JOIN sessions s ON s.user_id=u.id WHERE s.token=? AND s.expires>?', (digest(token), int(time.time()))).fetchone()

def public_user(u):
    return dict(id=u['id'], username=u['username'], google=bool(u['google_sub']), legacy_google=digest(u['google_sub'])[:24] if u['google_sub'] else None)

def session(c, u, old, secure):
    token = secrets.token_urlsafe(32); now = int(time.time())
    c.execute('DELETE FROM sessions WHERE expires<=? OR token=?', (now, digest(old)))
    c.execute('INSERT INTO sessions VALUES(?,?,?)', (digest(token), u['id'], now + SESSION_AGE))
    return cookie('ghichu_session', token, SESSION_AGE, secure)

def rate_limit(c, bucket, limit=20):
    now = int(time.time())
    c.execute('DELETE FROM auth_limits WHERE expires<=?', (now,))
    c.execute('INSERT INTO auth_limits VALUES(?,1,?) ON CONFLICT(bucket) DO UPDATE SET hits=hits+1', (bucket, now+300))
    hits = c.execute('SELECT hits FROM auth_limits WHERE bucket=?', (bucket,)).fetchone()[0]
    c.commit()
    if hits > limit: raise APIError(429, 'Quá nhiều lần thử. Vui lòng thử lại sau 5 phút.')

def validate_state(data):
    if not isinstance(data, dict): raise APIError(400, 'Dữ liệu không hợp lệ.')
    notes, groups = data.get('notes'), data.get('groups')
    if not isinstance(notes,list) or not isinstance(groups,list) or len(notes)>10000 or len(groups)>2000:
        raise APIError(400, 'Danh sách ghi chú hoặc nhóm không hợp lệ.')
    def check_ids(items):
        seen=set()
        for x in items:
            if not isinstance(x,dict) or not isinstance(x.get('id'),str) or not ID.fullmatch(x['id']) or x['id'] in seen:
                raise APIError(400, 'Mã ghi chú hoặc nhóm không hợp lệ/trùng lặp.')
            seen.add(x['id'])
    check_ids(notes); check_ids(groups)
    for g in groups:
        if not isinstance(g.get('name'),str): raise APIError(400, 'Tên nhóm không hợp lệ.')
    for n in notes:
        for key in ('title','body','drawing','style','color','mode','family','group','date','remind'):
            if key in n and not isinstance(n[key],str): raise APIError(400, 'Trường ghi chú không hợp lệ: '+key)
        for key in ('created','updated','w','h','order','deletedAt'):
            if key in n and (type(n[key]) not in (int,float) or not -1e16 < n[key] < 1e16): raise APIError(400, 'Số không hợp lệ: '+key)
        if n.get('family') and not FAMILY.fullmatch(n['family']): raise APIError(400, 'Mã gia đình không hợp lệ.')
        if n.get('drawing') and not MEDIA.fullmatch(n['drawing']): raise APIError(400, 'Nét vẽ không hợp lệ.')
        media=n.get('media',[])
        if not isinstance(media,list): raise APIError(400, 'Tệp đính kèm không hợp lệ.')
        for m in media:
            if not isinstance(m,dict) or m.get('type') not in ('image','video') or not isinstance(m.get('src'),str) or not MEDIA.fullmatch(m['src']) or not m['src'].startswith('data:'+m['type']+'/'):
                raise APIError(400, 'Tệp đính kèm không hợp lệ.')
    fam=data.get('family','')
    if not isinstance(fam,str) or fam and not FAMILY.fullmatch(fam): raise APIError(400, 'Mã gia đình không hợp lệ.')
    return {'notes':notes,'groups':groups,'family':fam}

def get_data(c, uid):
    row=c.execute('SELECT revision,payload FROM personal_data WHERE user_id=?',(uid,)).fetchone()
    return {'revision':row['revision'], 'state':json.loads(row['payload'])} if row else {'revision':0,'state':{'notes':[],'groups':[],'family':''}}

def google_verify(credential, client):
    try:
        from google.oauth2 import id_token
        from google.auth.transport.requests import Request
    except ImportError:
        raise APIError(503, 'Máy chủ chưa cài google-auth. Chạy python -m pip install -r requirements-personal.txt.')
    try:
        return id_token.verify_oauth2_token(credential, Request(), client)
    except ValueError:
        raise APIError(401, 'Google không xác thực được tài khoản.')
    except Exception:
        raise APIError(503, 'Không kết nối được dịch vụ xác thực Google.')

def dispatch(method, path, headers, body, secure=False, remote='local'):
    """Return (HTTP status, JSON dict, extra response headers)."""
    try:
        return _dispatch(method,path,headers,body,secure,remote)
    except APIError as e:
        return e.status, {'error':e.message}, []
    except sqlite3.Error:
        return 503, {'error':'Không truy cập được cơ sở dữ liệu. Kiểm tra quyền ghi thư mục data.'}, []

def _dispatch(method,path,headers,body,secure,remote):
    extra=[]; client=os.environ.get('GOOGLE_CLIENT_ID','').strip()
    raw=headers.get('Cookie',''); token=cookie_value(raw,'ghichu_session')
    if method=='POST':
        if headers.get('X-Notes-Request')!='1' or not headers.get('Content-Type','').lower().startswith('application/json'):
            raise APIError(403,'Yêu cầu không hợp lệ.')
        origin=headers.get('Origin',''); host=headers.get('Host','')
        allowed=os.environ.get('GHICHU_ORIGIN','').rstrip('/') or ('https://' if secure else 'http://')+host
        if origin != allowed: raise APIError(403,'Nguồn yêu cầu không hợp lệ.')
        if len(body)>MAX_BODY: raise APIError(413,'Dữ liệu lớn hơn 25 MB.')
        try: body=json.loads(body)
        except (ValueError,UnicodeError): raise APIError(400,'JSON không hợp lệ.')
        if not isinstance(body,dict): raise APIError(400,'JSON không hợp lệ.')
    with db_open() as c:
        if method=='GET' and path=='/api/personal/config':
            return 200, {'google_client_id':client}, extra
        if method=='GET' and path=='/api/personal/session':
            u=user_for(c,token)
            return 200, {'user':public_user(u) if u else None, **(get_data(c,u['id']) if u else {})}, extra
        if method!='POST': raise APIError(404,'Không tìm thấy API.')
        if path=='/api/personal/google-nonce':
            if not client: raise APIError(503,'Chưa cấu hình Google Client ID.')
            rate_limit(c,'nonce:'+remote,40)
            nonce=secrets.token_urlsafe(32); now=int(time.time())
            c.execute('DELETE FROM google_nonce WHERE expires<=?',(now,))
            c.execute('INSERT INTO google_nonce VALUES(?,?)',(digest(nonce),now+600))
            return 200, {'nonce':nonce}, [cookie('ghichu_nonce',nonce,600,secure)]
        if path in ('/api/personal/register','/api/personal/login','/api/personal/google'):
            rate_limit(c,'auth:'+remote,30)
            if path.endswith('/google'):
                if not client: raise APIError(503,'Chưa cấu hình Google Client ID.')
                credential=body.get('credential'); nonce=cookie_value(raw,'ghichu_nonce')
                if not isinstance(credential,str) or len(credential)>16000 or not nonce: raise APIError(400,'Phiên xác thực Google đã hết hạn.')
                info=google_verify(credential,client)
                if not isinstance(info.get('sub'),str) or not hmac.compare_digest(str(info.get('nonce','')),nonce): raise APIError(401,'Phiên Google không hợp lệ.')
                c.execute('BEGIN IMMEDIATE')
                if c.execute('DELETE FROM google_nonce WHERE token=? AND expires>?',(digest(nonce),int(time.time()))).rowcount!=1: raise APIError(401,'Phiên Google đã được sử dụng hoặc hết hạn.')
                u=c.execute('SELECT * FROM users WHERE google_sub=?',(info['sub'],)).fetchone()
                if not u:
                    uid=secrets.token_hex(16); c.execute('INSERT INTO users(id,google_sub,created) VALUES(?,?,?)',(uid,info['sub'],int(time.time())))
                    u=c.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
                extra.append(cookie('ghichu_nonce','',0,secure))
            else:
                name,pw=credentials(body)
                if path.endswith('/register'):
                    salt=secrets.token_bytes(16); ph=password_hash(pw,salt); uid=secrets.token_hex(16)
                    try: c.execute('INSERT INTO users(id,username,salt,password,created) VALUES(?,?,?,?,?)',(uid,name,salt,ph,int(time.time())))
                    except sqlite3.IntegrityError: raise APIError(409,'Tên đăng nhập đã tồn tại.')
                    u=c.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
                else:
                    u=c.execute('SELECT * FROM users WHERE username=?',(name,)).fetchone()
                    actual=password_hash(pw,u['salt'] if u else b'\0'*16)
                    if not u or not hmac.compare_digest(actual,u['password']): raise APIError(401,'Sai tên đăng nhập hoặc mật khẩu.')
            extra.append(session(c,u,token,secure))
            return 200, {'user':public_user(u), **get_data(c,u['id'])}, extra
        u=user_for(c,token)
        if not u: raise APIError(401,'Vui lòng đăng nhập lại.')
        if body.get('account')!=u['id']: raise APIError(409,'Tài khoản đã thay đổi ở tab khác.')
        if path=='/api/personal/logout':
            c.execute('DELETE FROM sessions WHERE token=?',(digest(token),))
            return 200, {'ok':True}, [cookie('ghichu_session','',0,secure)]
        if path=='/api/personal/link':
            name,pw=credentials(body)
            if u['username']: raise APIError(409,'Tài khoản đã có tên đăng nhập.')
            salt=secrets.token_bytes(16)
            try: c.execute('UPDATE users SET username=?,salt=?,password=? WHERE id=? AND username IS NULL',(name,salt,password_hash(pw,salt),u['id']))
            except sqlite3.IntegrityError: raise APIError(409,'Tên đăng nhập đã tồn tại.')
            return 200, {'user':public_user(c.execute('SELECT * FROM users WHERE id=?',(u['id'],)).fetchone())}, extra
        if path=='/api/personal/unlink':
            if not u['google_sub']: raise APIError(400,'Không thể gỡ cách đăng nhập duy nhất.')
            pw=body.get('password','')
            if not isinstance(pw,str) or len(pw)>256 or not u['password'] or not hmac.compare_digest(password_hash(pw,u['salt']),u['password']): raise APIError(401,'Mật khẩu không đúng.')
            c.execute('UPDATE users SET username=NULL,salt=NULL,password=NULL WHERE id=?',(u['id'],))
            return 200, {'user':public_user(c.execute('SELECT * FROM users WHERE id=?',(u['id'],)).fetchone())}, extra
        if path=='/api/personal/data':
            state=validate_state(body.get('state')); rev=body.get('revision')
            if type(rev) is not int or rev<0: raise APIError(400,'Phiên bản dữ liệu không hợp lệ.')
            payload=json.dumps(state,ensure_ascii=False,separators=(',',':'),allow_nan=False)
            c.execute('BEGIN IMMEDIATE')
            if not user_for(c,token): raise APIError(401,'Phiên đã hết hạn.')
            current=get_data(c,u['id'])
            if rev!=current['revision']:
                if state==current['state']: return 200, {'revision':current['revision']},extra
                return 409, {'error':'Dữ liệu đã thay đổi ở nơi khác.', 'revision':current['revision']},extra
            new=rev+1
            c.execute('INSERT INTO personal_data VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET revision=excluded.revision,payload=excluded.payload',(u['id'],new,payload))
            return 200, {'revision':new},extra
        raise APIError(404,'Không tìm thấy API.')

def install(handler):
    old_get,old_post=handler.do_GET,handler.do_POST
    def route(self,method,old):
        path=urlsplit(self.path).path
        if not path.startswith('/api/personal/'): return old(self)
        try:
            size=int(self.headers.get('Content-Length','0'))
            if size<0 or size>MAX_BODY: raise ValueError()
        except ValueError:
            return self.send_json({'error':'Dữ liệu quá lớn hoặc không hợp lệ.'},413)
        origin=os.environ.get('GHICHU_ORIGIN','')
        secure=origin.startswith('https://')
        status,payload,extra=dispatch(method,path,self.headers,self.rfile.read(size) if method=='POST' else b'',secure,self.client_address[0])
        data=json.dumps(payload,ensure_ascii=False).encode()
        self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Content-Length',str(len(data)))
        for key,value in extra: self.send_header(key,value)
        self.end_headers(); self.wfile.write(data)
    handler.do_GET=lambda self: route(self,'GET',old_get)
    handler.do_POST=lambda self: route(self,'POST',old_post)
