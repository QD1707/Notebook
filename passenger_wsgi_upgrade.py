"""Optional WSGI entrypoint for a demo on Passenger. No original file replaced."""
import io
import json
import mimetypes
import os
from http import HTTPStatus
from pathlib import Path
from urllib.parse import unquote
from wsgiref.headers import Headers
import app as original
import personal_api

STATIC = Path(__file__).resolve().parent / 'static'

def application(environ, start_response):
    path = environ.get('PATH_INFO', '/')
    method = environ.get('REQUEST_METHOD', 'GET').upper()
    headers = Headers([(k[5:].replace('_','-'),v) for k,v in environ.items() if k.startswith('HTTP_')])
    headers.add_header('Content-Type',environ.get('CONTENT_TYPE',''))
    if not headers.get('Host'):
        headers.add_header('Host',environ.get('SERVER_NAME','localhost'))
    secure = environ.get('wsgi.url_scheme')=='https' or os.environ.get('GHICHU_ORIGIN','').startswith('https://')
    def send(status, payload, extra=(), content_type='application/json; charset=utf-8'):
        if not isinstance(payload,bytes): payload=json.dumps(payload,ensure_ascii=False).encode()
        start_response(f'{status} {HTTPStatus(status).phrase}', [('Content-Type',content_type),('Content-Length',str(len(payload))),('Cache-Control','no-store'),*extra])
        return [b'' if method=='HEAD' else payload]
    if method not in ('GET','HEAD','POST'): return send(405,{'error':'method not allowed'})
    body=b''
    if method=='POST':
        try:
            size=int(environ.get('CONTENT_LENGTH') or '0')
            if not 0<=size<=personal_api.MAX_BODY: raise ValueError()
        except ValueError: return send(413,{'error':'Dữ liệu quá lớn'})
        body=environ['wsgi.input'].read(size)
    if path.startswith('/api/personal/'):
        status,data,extra=personal_api.dispatch(method,path,headers,body,secure,environ.get('REMOTE_ADDR','local'))
        return send(status,data,extra)
    if path=='/api/config': return send(200,{'google_client_id':os.environ.get('GOOGLE_CLIENT_ID','')})
    if path in ('/api/ping','/api/bye'): return send(200,{'ok':True})
    match=original.ROUTE.fullmatch(unquote(path).lower())
    if match and method=='POST':
        # Same shared-note protocol and existing data/families.json as the old server.
        try:
            req=json.loads(body or b'{}');since=int(req.get('since',0));incoming=[n for n in req.get('notes',[]) if isinstance(n,dict) and isinstance(n.get('id'),str)]
        except (ValueError,TypeError,AttributeError): return send(400,{'error':'dữ liệu sai'})
        # File lock across Passenger worker processes on Linux. Original file format unchanged.
        import fcntl
        original.DATA.mkdir(exist_ok=True)
        with original.LOCK, open(original.DATA/'families.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            db=original.load_store();fam=db.setdefault(match.group(1),{'rev':0,'notes':{}});changed=False
            for n in incoming:
                old=fam['notes'].get(n['id'])
                if old is None or n.get('updated',0)>=old.get('updated',0):
                    fam['rev']+=1;n['_rev']=fam['rev']
                    if n.get('deleted'): n.update(media=[],drawing='',body='',title='')
                    fam['notes'][n['id']]=n;changed=True
            if changed: original.save_store(db)
            result={'rev':fam['rev'],'notes':[n for n in fam['notes'].values() if n.get('_rev',0)>since]}
        return send(200,result)
    if method not in ('GET','HEAD') or path.startswith('/api/'): return send(404,{'error':'not found'})
    file=(STATIC / (path.lstrip('/') or 'index.html')).resolve()
    if STATIC.resolve() not in file.parents or not file.is_file(): return send(404,{'error':'not found'})
    typ=mimetypes.guess_type(str(file))[0] or 'application/octet-stream'
    if typ.startswith('text/') or typ in ('application/javascript',): typ+='; charset=utf-8'
    return send(200,file.read_bytes(),content_type=typ)
