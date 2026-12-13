import http.client as h,ssl,json,pathlib
k=(pathlib.Path.home()/'.config/codex-http/api.key').read_text().strip()
for c in (h.HTTPConnection('127.0.0.1',8787,timeout=190),h.HTTPSConnection('192.168.101.212',8788,context=ssl.create_default_context(cafile='server.crt'),timeout=190)):
 def req(body=None,auth=True):
  path='/v1/models' if body is None else '/v1/chat/completions'
  c.request('GET' if body is None else 'POST',path,body if body is None else json.dumps(body),headers={'Content-Type':'application/json','Authorization':'Bearer '+k if auth else 'invalid'})
  r=c.getresponse(); b=r.read(); print(c.host,path,r.status,b[:350],flush=True);return r.status,b
 assert req(auth=False)[0]==401
 assert req()[0]==200
 assert req({})[0]==400
s,b=req(dict(model='codex',messages=[dict(role='user',content='Return just the word PONG')]))
assert s==200 and 'PONG' in json.loads(b)['choices'][0]['message']['content']
