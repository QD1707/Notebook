"""Run with Python; optional browser test uses Playwright + Chromium."""
import json, os, tempfile, threading, unittest
from pathlib import Path
from urllib.request import Request, build_opener, HTTPCookieProcessor
from urllib.error import HTTPError
from http.cookiejar import CookieJar
import app, personal_api

class TestUpgrade(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(); personal_api.DB=Path(cls.tmp.name)/'personal.sqlite3'
        cls.srv=app.QuietServer(('127.0.0.1',0),app.Handler);cls.base='http://127.0.0.1:'+str(cls.srv.server_port)
        cls.thread=threading.Thread(target=cls.srv.serve_forever,daemon=True);cls.thread.start()
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown();cls.srv.server_close();cls.tmp.cleanup()
    def client(self): return build_opener(HTTPCookieProcessor(CookieJar()))
    def api(self,c,path,body=None):
        req=Request(self.base+'/api/personal/'+path,data=json.dumps(body).encode() if body is not None else None,headers={'Origin':self.base,'Content-Type':'application/json','X-Notes-Request':'1'})
        try:
            with c.open(req) as r: return r.status,json.load(r)
        except HTTPError as e: return e.code,json.load(e)
    def test_accounts_persistence_and_isolation(self):
        a,b=self.client(),self.client();code,d=self.api(a,'register',{'username':'tester','password':'password123'});self.assertEqual(code,200);uid=d['user']['id']
        note={'id':'note1','title':'test','body':'private','deleted':True,'deletedAt':123,'media':[]};state={'notes':[note],'groups':[{'id':'group1','name':'Group'}],'family':''}
        self.assertEqual(self.api(a,'data',{'account':uid,'revision':0,'state':state})[0],200)
        self.assertEqual(self.api(b,'data',{'account':uid,'revision':0,'state':state})[0],401)
        _,other=self.api(b,'register',{'username':'second','password':'password123'});self.assertNotEqual(uid,other['user']['id']);self.assertEqual(other['state']['notes'],[])
        self.assertEqual(self.api(b,'data',{'account':uid,'revision':1,'state':state})[0],409)
        self.assertEqual(self.api(a,'data',{'account':uid,'revision':0,'state':{'notes':[],'groups':[],'family':''}})[0],409)
        self.assertEqual(self.api(a,'logout',{'account':uid})[0],200);self.assertIsNone(self.api(a,'session')[1]['user'])
        self.assertEqual(self.api(a,'login',{'username':'tester','password':'wrongpw'})[0],401)
        _,d=self.api(a,'login',{'username':'tester','password':'password123'});self.assertEqual(d['state'],state);self.assertEqual(d['revision'],1)
        # Reopen DB on a different connection and session from a clean browser.
        c=self.client();_,d=self.api(c,'login',{'username':'tester','password':'password123'});self.assertEqual(d['state'],state)
        self.assertEqual(self.api(c,'register',{'username':'tester','password':'password123'})[0],409)
    def test_google_nonce_and_verified_identity(self):
        from unittest.mock import patch
        with patch.dict(os.environ,{'GOOGLE_CLIENT_ID':'test.apps.googleusercontent.com'}):
            c=self.client();_,d=self.api(c,'google-nonce',{});nonce=d['nonce']
            with patch.object(personal_api,'google_verify',return_value={'sub':'mock-google','nonce':'invalid'}): self.assertEqual(self.api(c,'google',{'credential':'mock'})[0],401)
            with patch.object(personal_api,'google_verify',return_value={'sub':'mock-google','nonce':nonce}):
                code,d=self.api(c,'google',{'credential':'mock'});self.assertEqual(code,200);uid=d['user']['id'];self.assertTrue(d['user']['google'])
            _,d=self.api(c,'google-nonce',{});nonce=d['nonce']
            with patch.object(personal_api,'google_verify',return_value={'sub':'mock-google','nonce':nonce}):
                _,d=self.api(c,'google',{'credential':'mock'});self.assertEqual(uid,d['user']['id'])
            self.assertEqual(self.api(c,'link',{'account':uid,'username':'googlelinked','password':'password123'})[0],200)
            _,d=self.api(self.client(),'login',{'username':'googlelinked','password':'password123'});self.assertEqual(uid,d['user']['id'])
    def test_validation(self):
        c=self.client();_,d=self.api(c,'register',{'username':'validator','password':'password123'});uid=d['user']['id']
        self.assertEqual(self.api(c,'data',{'account':uid,'revision':0,'state':{'notes':[],'groups':[{'id':'\"><script>','name':'bad'}]}})[0],400)
        req=Request(self.base+'/api/personal/logout',data=b'{}',headers={'Content-Type':'application/json','Origin':'https://evil.example','X-Notes-Request':'1'})
        with self.assertRaises(HTTPError) as e: c.open(req)
        self.assertEqual(e.exception.code,403)
if __name__=='__main__': unittest.main(verbosity=2)
