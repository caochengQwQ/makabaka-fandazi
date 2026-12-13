"""Run on the client computer with api.key and server.crt in the same directory."""
import http.client, json, pathlib, ssl, sys
folder=pathlib.Path(__file__).resolve().parent
context=ssl.create_default_context(cafile=str(folder/'server.crt'))
conn=http.client.HTTPSConnection('192.168.101.212',8788,context=context,timeout=195)
key=(folder/'api.key').read_text().strip()
prompt=' '.join(sys.argv[1:]) or '请只回复 PONG'
conn.request('POST','/v1/chat/completions',json.dumps({'model':'codex','messages':[{'role':'user','content':prompt}]}),{'Authorization':'Bearer '+key,'Content-Type':'application/json'})
r=conn.getresponse()
d=json.load(r)
if r.status!=200:sys.exit(str(d))
print(d['choices'][0]['message']['content'])
