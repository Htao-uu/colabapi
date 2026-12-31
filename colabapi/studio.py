"""Local-first web desktop UI, using the original Colab lifecycle and PTY backend."""
from __future__ import annotations

import hmac
import json
import os
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlsplit

from . import daemonctl, i18n, localpty, timing
from .platform import IS_WINDOWS, IS_LINUX, config_dir, data_dir

class Controller:
    """Only local, explicitly requested actions. No allocation on launch."""
    def __init__(self, demo=False):
        self.demo = demo
        try:
            self.theme = (config_dir() / "studio-theme.txt").read_text().strip() if not demo else "light"
        except OSError:
            self.theme = "light"
        if self.theme not in {"light","dark"}: self.theme = "light"
        self.lock = threading.RLock()
        self.selected = "studio-l4" if demo else None
        self.dead = set()
        self.stats = None
        self.history = {k: deque(maxlen=48) for k in ("cpu", "ram", "gpu", "vram")}
        self.reason = ""
        self.generation = 0
        self.seq = 0
        self.output = deque(maxlen=1600)
        self.attachment = None
        self.kind = ""
        self.title = ""
        self.closed = threading.Event()
        self.cols, self.rows = 92, 28
        self.session_error = ""
        self.sampler = None
        if not demo:
            from .sampling import Sampler
            self.sampler = Sampler(self.open_stats_stream, self.on_sample)
            self.sampler.start()
            threading.Thread(target=self.check_loop, daemon=True).start()

    @staticmethod
    def open_stats_stream(name):
        from .colabcli import ColabCLI
        from .monitor import STREAM_SNIPPET
        cli=ColabCLI();cli.session=name
        return cli.exec_stream(STREAM_SNIPPET)

    def rows_data(self):
        if self.demo:
            return [{"name":"studio-l4","runtime":"l4","status":"active","remaining":"7h 42m"},
                    {"name":"research-cpu","runtime":"cpu","status":"active","remaining":"10h 15m"}]
        from .config import SessionStore
        try:
            rows = SessionStore.load().active()
            self.session_error = ""
        except Exception as e:
            self.session_error = str(e)[:200]
            return []
        result = []
        for s in rows:
            rem = timing.remaining(s.started_at, s.max_lifetime_hours)
            result.append({"name":s.name,"runtime":s.runtime,
                           "status":"expired" if s.name in self.dead else "active",
                           "remaining":timing.human_duration(rem) if rem is not None and rem>0 else "—"})
        return result

    def check_loop(self):
        from .config import SessionStore
        from .cli import _session_states
        while not self.closed.is_set():
            try:
                rows = SessionStore.load().active()
                states = _session_states(rows) if rows else {}
                with self.lock:
                    self.dead = {k for k,v in states.items() if v is not None}
            except Exception:
                pass
            self.closed.wait(20)

    def on_sample(self, stats, reason):
        with self.lock:
            self.stats = stats
            self.reason = str(reason)[:180]
            if not stats:
                return
            g = (stats.get("gpus") or [{}])[0]
            mt = stats.get("mem_total") or 0
            gt = g.get("mem_total") or 0
            metrics = {"cpu":stats.get("cpu"),"ram":(stats.get("mem_used") or 0)/mt*100 if mt else None,
                       "gpu":g.get("util"),"vram":(g.get("mem_used") or 0)/gt*100 if gt else None}
            for k,v in metrics.items():
                if v is not None: self.history[k].append(round(max(0,min(100,float(v))),1))

    def select(self, name):
        if name not in {r["name"] for r in self.rows_data()}:
            raise ValueError("Unknown session")
        with self.lock:
            if name != self.selected:
                self.selected = name
                self.stats = None
                self.reason = ""
                for v in self.history.values(): v.clear()
                if self.sampler: self.sampler.watch(name)

    def snapshot(self):
        with self.lock:
            rows = self.rows_data()
            names = [r["name"] for r in rows]
            if self.selected not in names:
                next_name = names[0] if names else None
                if self.selected != next_name:
                    self.selected = next_name
                    self.stats = None
                    for v in self.history.values(): v.clear()
                    if self.sampler: self.sampler.watch(next_name)
            signed = (Path.home()/".config/colab-cli/token.json").is_file() if not self.demo else True
            stats = self.stats
            history = {k:list(v) for k,v in self.history.items()}
            if self.demo:
                active = self.selected == "studio-l4"
                stats = {"cpu":17.8,"mem_used":5427,"mem_total":13004,
                         "gpus":[{"name":"NVIDIA L4","util":68,"mem_used":12288,"mem_total":23034,"temp":54}] if active else []}
                history = {"cpu":[12,20,15,30,21,29,17.8],"ram":[32,36,38,39,42,41.7],
                           "gpu":[29,48,45,72,66,74,68] if active else [],
                           "vram":[31,36,43,51,53,53.4] if active else []}
            return {"demo":self.demo,"sessions":rows,"selected":self.selected,"signed_in":signed,
                    "keepalive":False if self.demo else daemonctl.is_running(),
                    "stats":stats,"history":history,"reason":self.reason or self.session_error,
                    "generation":self.generation,"terminal_title":self.title,"attached":bool(self.attachment),
                    "kind":self.kind,"theme":self.theme,"language":i18n.current_language(),"languages":i18n.languages()}

    def emit(self, text, generation):
        with self.lock:
            if generation != self.generation: return
            self.seq += 1
            self.output.append((self.seq, str(text)))

    def poll(self, since, generation):
        with self.lock:
            return {"generation":self.generation,"next":self.seq,
                    "chunks":[s for seq,s in self.output if generation!=self.generation or seq>since],
                    "attached":bool(self.attachment)}

    def close_attachment(self):
        with self.lock:
            old,self.attachment = self.attachment,None
            self.kind=""
        if old:
            try: old.close()
            except Exception: pass

    def start_action(self, action, name=None):
        if self.demo: raise ValueError("Demo is read-only")
        commands={"new":["run"],"login":["login"],"logout":["logout"],"runtimes":["runtimes"],
                  "sessions":["sessions"],"doctor":["doctor"],"service-install":["service","install"],
                  "service-status":["service","status"],"service-uninstall":["service","uninstall"]}
        if action in {"shell","monitor","stop","delete","repl","status"}:
            match=next((r for r in self.rows_data() if r["name"]==name),None)
            if match is None: raise ValueError("Select a valid session")
            if action=="delete" and match["status"]!="expired": raise ValueError("Only expired entries can be deleted")
            if action=="delete": commands["delete"]=["stop",name,"--keep-remote"]
            elif action!="shell": commands[action]=[action,name]
        elif action not in commands:
            raise ValueError("Unknown action")
        self.close_attachment()
        with self.lock:
            self.generation+=1
            g=self.generation
            self.output.clear()
            self.title=i18n.tr({"new":"New runtime","shell":"Open shell","monitor":"Resource monitor","stop":"Release runtime",
                                 "delete":"Delete expired entry","login":"Sign in to Google","logout":"Sign out",
                                 "repl":"Python REPL","status":"Status","runtimes":"List runtimes","sessions":"List sessions",
                                 "doctor":"Doctor","service-install":"Install keep-alive service",
                                 "service-status":"Service status","service-uninstall":"Uninstall service"}[action])
            if name: self.title += " · "+name
            self.kind="shell" if action=="shell" else "command"
        def sink(s):self.emit(s,g)
        def done(code=0):
            with self.lock:
                if g==self.generation:
                    self.emit("\r\n[ColabAPI] "+i18n.tr("Command finished (exit {0})",code)+"\r\n",g)
                    old,self.attachment=self.attachment,None
                    self.kind=""
                    if old:
                        try:old.close()
                        except Exception:pass
        if action=="shell":
            from .terminal import HardenedConsole
            console=HardenedConsole(name,sink=sink,note=lambda m:sink("\r\n[ColabAPI] "+i18n.translate_note(m)+"\r\n"),
                                    size_fn=lambda:(self.cols,self.rows),persist=True)
            with self.lock:self.attachment=console
            try: thread=console.start()
            except Exception:
                self.close_attachment();raise
            def join():
                thread.join()
                done(getattr(console,"_exit_code",0))
            threading.Thread(target=join,daemon=True).start()
            return
        args=commands[action]
        if not localpty.available():
            if not IS_WINDOWS:raise RuntimeError("PTY unavailable")
            subprocess.Popen(["cmd.exe","/k"]+localpty.cli_argv()+args,creationflags=getattr(subprocess,"CREATE_NEW_CONSOLE",0))
            sink(i18n.tr("Windows opened an external terminal."))
            done()
            return
        proc=localpty.LocalCommand(localpty.cli_argv()+args,sink,on_exit=done,cols=self.cols,rows=self.rows)
        with self.lock:self.attachment=proc
        try:proc.start()
        except Exception:
            self.close_attachment();raise

    def perform(self, action, data):
        if action=="select":self.select(data["name"]);return
        if action=="language":
            i18n.set_language(data["code"],persist=not self.demo);return
        if action=="theme":
            theme=data.get("theme")
            if theme not in {"light","dark"}:raise ValueError("Invalid theme")
            if not self.demo:
                folder=config_dir();folder.mkdir(parents=True,exist_ok=True)
                tmp=folder/"studio-theme.txt.tmp";tmp.write_text(theme+"\n");tmp.replace(folder/"studio-theme.txt")
            self.theme=theme
            return
        if action=="quit":self.closed.set();return
        if self.demo:raise ValueError("Demo is read-only")
        if action=="keepalive":
            wanted=data.get("enabled") is True
            if wanted and not daemonctl.is_running():daemonctl.start()
            elif not wanted and daemonctl.is_running():daemonctl.stop()
        elif action=="disconnect":self.close_attachment()
        elif action=="input":
            text=data.get("text","")
            if not isinstance(text,str) or len(text)>65536:raise ValueError("Invalid terminal input")
            with self.lock:
                if self.attachment and data.get("generation")==self.generation:self.attachment.send(text)
        elif action=="resize":
            c,r=int(data["cols"]),int(data["rows"])
            if not 10<=c<=400 or not 4<=r<=160:raise ValueError("Invalid terminal size")
            with self.lock:
                self.cols,self.rows=c,r
                if self.attachment:self.attachment.resize(c,r)
        else:self.start_action(action,data.get("name"))

    def close(self):
        self.closed.set()
        self.close_attachment()
        if self.sampler:self.sampler.stop()

class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,controller):
        self.controller=controller
        self.token=secrets.token_urlsafe(32)
        super().__init__(("127.0.0.1",0), Handler)
        self.origin=f"http://127.0.0.1:{self.server_port}"
    @property
    def url(self):return self.origin+"/#"+self.token

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def valid_host(self):
        return self.headers.get("Host")==f"127.0.0.1:{self.server.server_port}"
    def authorized(self):
        return self.valid_host() and hmac.compare_digest(self.headers.get("X-ColabAPI-Token",""),self.server.token) and self.headers.get("Origin",self.server.origin)==self.server.origin
    def send_bytes(self,data,ctype,status=200):
        self.send_response(status);self.send_header("Content-Type",ctype)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Content-Length",str(len(data)));self.end_headers()
        try:self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError):pass
    def json(self,data,status=200):
        self.send_bytes(json.dumps(data,ensure_ascii=False).encode(),"application/json; charset=utf-8",status)
    def do_GET(self):
        from urllib.parse import parse_qs
        import mimetypes
        if not self.valid_host():return self.json({"error":"Invalid host"},403)
        u=urlsplit(self.path); p=u.path
        if p.startswith("/api/"):
            if not self.authorized():return self.json({"error":"Unauthorized"},403)
            c=self.server.controller
            try:
                if p=="/api/state":return self.json(c.snapshot())
                if p=="/api/poll":
                    q=parse_qs(u.query)
                    return self.json(c.poll(int(q.get("since",["0"])[0]),int(q.get("generation",["-1"])[0])))
                if p=="/api/locale":
                    i18n.languages()
                    return self.json(i18n._catalogs.get(i18n.current_language(),("",{}))[1])
            except Exception as e:return self.json({"error":str(e)[:240]},400)
            return self.json({"error":"Not found"},404)
        name="index.html" if p=="/" else p.lstrip("/")
        allowed={"index.html","app.js","app.css","xterm.js","xterm.css","fit.js","icons.js"}
        if name not in allowed:return self.json({"error":"Not found"},404)
        data=files("colabapi").joinpath("web").joinpath(name).read_bytes()
        return self.send_bytes(data,mimetypes.guess_type(name)[0] or "application/octet-stream")
    def do_POST(self):
        if not self.authorized():return self.json({"error":"Unauthorized"},403)
        if self.path!="/api/action":return self.json({"error":"Not found"},404)
        try:
            length=int(self.headers.get("Content-Length","0"))
            if length>100000 or length<1 or self.headers.get_content_type()!="application/json":raise ValueError("Invalid request")
            data=json.loads(self.rfile.read(length));action=data.pop("action")
            self.server.controller.perform(action,data)
            self.json({"ok":True})
        except Exception as e:self.json({"error":str(e)[:240]},400)

def run(demo=False,browser=False,headless=False):
    c=Controller(demo)
    try:server=Server(c)
    except Exception:c.close();raise
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        if headless:
            print(server.url,flush=True)
        elif not browser:
            if IS_LINUX and Path("/usr/bin/python3").is_file():
                native=Path(__file__).with_name("studio_native.py")
                try:
                    probe=subprocess.run(["/usr/bin/python3",str(native),"--probe"],capture_output=True,timeout=8)
                except (OSError,subprocess.TimeoutExpired):
                    probe=None
                if probe and probe.returncode==0:
                    proc=subprocess.Popen(["/usr/bin/python3",str(native),server.url])
                    while not c.closed.wait(0.5):
                        if proc.poll() is not None:break
                    if proc.poll() is None:proc.terminate()
                    return 0
            try:
                import webview
                window=webview.create_window("ColabAPI",server.url,width=1250,height=850,min_size=(900,640))
                webview.start()
                return 0
            except Exception:
                # A browser app window is supported when native WebView is absent.
                pass
            exe=next((shutil.which(name) for name in ("chromium","google-chrome","microsoft-edge","chromium-browser") if shutil.which(name)),None)
            if exe:
                with tempfile.TemporaryDirectory(prefix="colabapi-studio-") as profile:
                    proc=subprocess.Popen([exe,"--app="+server.url,"--user-data-dir="+profile,"--no-first-run","--no-default-browser-check"])
                    while not c.closed.wait(0.5):
                        if proc.poll() is not None:break
                    if proc.poll() is None:proc.terminate()
                    return 0
            else:
                raise RuntimeError(i18n.tr("No native desktop engine found. Install GTK/WebKit or pywebview; use --browser only if you want a browser tab."))
        else:webbrowser.open(server.url)
        while not c.closed.wait(0.5):pass
    except KeyboardInterrupt:pass
    finally:
        c.close();server.shutdown();server.server_close()
    return 0


def install_desktop_entry():
    """Explicitly create an OS app shortcut on Linux (no root/no login)."""
    import sys
    if not IS_LINUX:
        raise RuntimeError("Linux-only desktop shortcut; on Windows use colabapi register.")
    apps=Path(os.environ.get("XDG_DATA_HOME") or Path.home()/".local/share")/"applications"
    apps.mkdir(parents=True,exist_ok=True)
    icon_path=data_dir()/"studio-icon.png"
    icon_path.parent.mkdir(parents=True,exist_ok=True)
    icon_path.write_bytes(files("colabapi").joinpath("assets/colabapi.png").read_bytes())
    exe=sys.executable.replace(chr(92),chr(92)*2).replace(chr(34),chr(92)+chr(34)).replace("%","%%")
    entry=apps/"colabapi-studio.desktop"
    entry.write_text("[Desktop Entry]\nType=Application\nName=ColabAPI Studio\nName[zh_CN]=ColabAPI 云端计算管理器\nComment=Manage Colab cloud runtimes\nExec=\""+exe+"\" -m colabapi ui\nIcon="+str(icon_path)+"\nTerminal=false\nCategories=Development;Utility;\nStartupNotify=true\n",encoding="utf-8")
    return entry
