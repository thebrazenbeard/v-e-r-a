"""Bounded synthetic acceptance of the exact independently built backend.
Runs only in the disposable hosted Windows test job. No private data or live model.
"""
import argparse, hashlib, http.client, json, os, platform, re, socket, subprocess, tempfile, threading, time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

EXPECTED="30b17638deea0fc28fbe1ea734d908a716ac356b391aa13be0f58c80a43d035e"
BUILD_COMMIT="8555a5cf945031bc6075f34a792a5bd91b09b9ab"
checks=[]
def require(name, condition):
    if not condition:
        raise AssertionError(name)
    checks.append(name)
    print("PASS:",name,flush=True)

class Model(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,status,payload):
        raw=json.dumps(payload).encode()
        self.send_response(status);self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        if self.path=="/api/tags":
            self.reply(200,{"models":[{"name":"synthetic-fixture:only"}]})
        else:
            self.reply(404,{"error":"not found"})
    def do_POST(self):
        if self.path!="/v1/chat/completions":
            self.reply(404,{"error":"not found"});return
        data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append(data)
        self.reply(200,{"choices":[{"message":{"content":"Synthetic acceptance reply."},"finish_reason":"stop"}]})

def request(port,path,method="GET",payload=None,headers=None):
    conn=http.client.HTTPConnection("127.0.0.1",port,timeout=8)
    h=dict(headers or {})
    body=None
    if payload is not None:
        body=json.dumps(payload).encode()
        h["Content-Type"]="application/json"
    try:
        conn.request(method,path,body=body,headers=h)
        r=conn.getresponse()
        raw=r.read(1048577)
        if len(raw)>1048576: raise ValueError("response exceeds test bound")
        return r.status,json.loads(raw)
    finally: conn.close()

def main():
    a=argparse.ArgumentParser()
    a.add_argument("exe",type=Path);a.add_argument("receipt",type=Path)
    args=a.parse_args()
    if os.name!="nt" or os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("RUNNER_ENVIRONMENT")!="github-hosted":
        raise SystemExit("Requires disposable GitHub-hosted Windows runner")
    exe=args.exe.resolve(strict=True)
    require("exact backend digest",hashlib.file_digest(exe.open("rb"),"sha256").hexdigest()==EXPECTED)
    model=ThreadingHTTPServer(("127.0.0.1",0),Model);model.calls=[]
    thread=threading.Thread(target=model.serve_forever,daemon=True);thread.start()
    proc=None;port=None;cleanup=False
    try:
        with tempfile.TemporaryDirectory(prefix="vera-acceptance-") as tmp:
            log=Path(tmp)/"backend.log"
            # No private configuration or workflow token is passed to the executable.
            env={k:v for k,v in os.environ.items() if k.upper() in {"SYSTEMROOT","WINDIR","COMSPEC","PATH","PATHEXT","TEMP","TMP","SYSTEMDRIVE","PROCESSOR_ARCHITECTURE","NUMBER_OF_PROCESSORS"}}
            try:
                with log.open("wb") as stream:
                    proc=subprocess.Popen([str(exe),"--port","0","--no-browser","--ollama-url",f"http://127.0.0.1:{model.server_port}"],cwd=tmp,env=env,stdout=stream,stderr=subprocess.STDOUT)
                    deadline=time.monotonic()+40
                    while time.monotonic()<deadline:
                        if proc.poll() is not None: raise RuntimeError("backend exited before readiness")
                        text=log.read_bytes()[:8192].decode("utf-8",errors="replace")
                        match=re.search(r"Vera Desktop Codec: http://127\.0\.0\.1:(\d+)/",text)
                        if match:
                            port=int(match[1]);break
                        time.sleep(.15)
                    require("backend reports ephemeral loopback port",port is not None and 0<port<65536 and port!=model.server_port)
                    status,session=request(port,"/api/session")
                    require("session response-only",status==200 and session["mode"]=="response_only" and isinstance(session["token"],str) and len(session["token"])>=32)
                    headers={"X-Vera-Session":session["token"],"Origin":f"http://127.0.0.1:{port}"}
                    require("unauthenticated inventory rejected",request(port,"/api/models")[0]==403)
                    require("wrong host rejected",request(port,"/api/session",headers={"Host":"example.invalid"})[0]==403)
                    status,models=request(port,"/api/models",headers=headers)
                    require("actual model inventory forwarded",status==200 and models["models"]==["synthetic-fixture:only"])
                    status,state=request(port,"/api/status",headers=headers)
                    require("no live effects or memory",status==200 and state["authority"]=="response_only" and state["external_actions"]=="not_connected" and state["durable_memory"]=="not_connected")
                    status,inventory=request(port,"/api/ecosystem",headers=headers)
                    require("exact 44-entry read-only public inventory",status==200 and len(inventory["source_collection"])==44 and inventory["counts"]["total_relevant"]==44 and inventory["portfolio_relevant"]==[])
                    require("inventory session check",request(port,"/api/ecosystem")[0]==403)
                    chat={"model":"synthetic-fixture:only","messages":[{"role":"user","content":"Synthetic acceptance question."}]}
                    status,answer=request(port,"/api/chat","POST",chat,headers)
                    require("actual chat round trip",status==200 and answer["reply"]=="Synthetic acceptance reply." and answer["mode"]=="response_only")
                    require("model observed exactly one bounded conversation",len(model.calls)==1 and model.calls[0]["stream"] is False and model.calls[0]["messages"][-1]==chat["messages"][0] and model.calls[0]["max_tokens"]==512)
                    require("cross-origin chat refused",request(port,"/api/chat","POST",chat,{**headers,"Origin":"https://example.invalid"})[0]==403)
                    require("unknown model refused",request(port,"/api/chat","POST",{**chat,"model":"not-installed"},headers)[0]==400)
                    require("tool field refused",request(port,"/api/chat","POST",{**chat,"tools":[]},headers)[0]==400)
                    require("vault inactive",request(port,"/api/transcript",headers=headers)[0]==403)
                    require("goal provider inactive",request(port,"/api/goals/current",headers=headers)[0]==403)
                    require("no extra model calls after refusals",len(model.calls)==1)
            finally:
                if proc is not None:
                    # Tear down only this test's process tree on the disposable runner.
                    if proc.poll() is None:
                        subprocess.run(["taskkill","/PID",str(proc.pid),"/T","/F"],check=True,timeout=15,capture_output=True)
                    proc.wait(timeout=10)
                    if port is not None:
                        with socket.socket() as s:
                            s.settimeout(2)
                            cleanup=s.connect_ex(("127.0.0.1",port))!=0
                    else: cleanup=True
    finally:
        model.shutdown();model.server_close();thread.join(timeout=5)
    require("owned test process exited and listener closed",cleanup and proc is not None and proc.poll() is not None)
    receipt={"classification":"synthetic_response_only_acceptance_not_deployment_clearance","backend_sha256":EXPECTED,"build_commit":BUILD_COMMIT,"build_run":46904715414,"acceptance_run":os.environ.get("GITHUB_RUN_ID"),"acceptance_commit":os.environ.get("GITHUB_SHA"),"runner":platform.platform(),"checks":checks,"synthetic_model_calls":len(model.calls),"cleanup":"owned process tree forced termination; listener closure verified","live_inference":False,"native_ui":False,"speech_or_facial_rendering":False}
    args.receipt.write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(receipt,indent=2),flush=True)

if __name__=="__main__": main()
