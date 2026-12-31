"""Local API and presentation tests; no real Colab credentials or compute."""
import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from colabapi import studio, i18n

class StudioTests(unittest.TestCase):
    def setUp(self):
        self.c=studio.Controller(demo=True)
        self.s=studio.Server(self.c)
        self.t=threading.Thread(target=self.s.serve_forever,daemon=True)
        self.t.start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)
        self.addCleanup(self.c.close)

    def request(self,path,body=None,authorized=True,origin=None):
        headers={"X-ColabAPI-Token":self.s.token} if authorized else {}
        if body is not None:headers["Content-Type"]="application/json"
        if origin is not None:headers["Origin"]=origin
        c=http.client.HTTPConnection("127.0.0.1",self.s.server_port,timeout=4)
        try:
            c.request("POST" if body is not None else "GET",path,json.dumps(body) if body is not None else None,headers=headers)
            r=c.getresponse();data=r.read()
            return r.status, json.loads(data) if r.getheader("Content-Type","").startswith("application/json") else data
        finally:c.close()

    def action(self,action,**kwargs):return self.request("/api/action",{"action":action,**kwargs})

    def test_assets_and_access_controls(self):
        for path in ["/","/app.css","/app.js","/xterm.js","/fit.js","/icons.js"]:
            status,body=self.request(path,authorized=False);self.assertEqual(status,200,path);self.assertGreater(len(body),100)
        self.assertEqual(self.request("/api/state",authorized=False)[0],403)
        self.assertEqual(self.request("/api/state",origin="https://other.example")[0],403)
        self.assertEqual(self.request("/api/action",{"action":"select","name":"studio-l4"},origin="https://other.example")[0],403)
        self.assertEqual(self.request("/../../etc/passwd")[0],404)
    def test_demo_never_allocates(self):
        status,data=self.request("/api/state");self.assertEqual(status,200);self.assertTrue(data["demo"])
        self.assertEqual(len(data["sessions"]),2);self.assertEqual(data["stats"]["gpus"][0]["name"],"NVIDIA L4")
        for action in ("new","shell","stop","login","logout","keepalive"):
            self.assertEqual(self.action(action,name="studio-l4",enabled=True)[0],400)
        self.assertEqual(self.action("select",name="unknown")[0],400)
        self.assertEqual(self.action("select",name="research-cpu")[0],200)
        self.assertEqual(self.request("/api/state")[1]["stats"]["gpus"],[])
    def test_language_theme(self):
        self.assertEqual(self.action("theme",theme="dark")[0],200)
        self.assertEqual(self.request("/api/state")[1]["theme"],"dark")
        self.assertEqual(self.action("theme",theme="light")[0],200)
        self.assertEqual(self.action("theme",theme="invalid")[0],400)
        self.assertEqual(self.action("language",code="en")[0],200)
        self.assertEqual(self.request("/api/state")[1]["language"],"en")
        self.assertEqual(self.action("language",code="zh-CN")[0],200)
        self.assertEqual(self.request("/api/locale")[1]["Resource overview"],"资源总览")
    def test_output_generation(self):
        self.c.emit("first",0)
        self.c.emit("ignored",9)
        p=self.request("/api/poll?since=0&generation=0")[1]
        self.assertEqual(p["chunks"],["first"])
        self.assertEqual(self.request(f"/api/poll?since={p['next']}&generation=0")[1]["chunks"],[])
    def test_no_destructive_dispatch(self):
        self.c.demo=False
        with patch.object(self.c,"rows_data",return_value=[{"name":"sample","runtime":"l4","status":"active","remaining":"—"}]), \
             patch.object(studio.localpty,"available",return_value=True), \
             patch.object(studio.localpty,"LocalCommand") as command, \
             patch.object(studio.localpty,"cli_argv",return_value=["colabapi"]):
            self.c.start_action("new")
            self.assertEqual(command.call_args.args[0],["colabapi","run"])
            self.c.start_action("stop","sample")
            self.assertEqual(command.call_args.args[0],["colabapi","stop","sample"])
            with self.assertRaises(ValueError):self.c.start_action("delete","sample")
            with self.assertRaises(ValueError):self.c.start_action("new; rm -rf /","sample")
            with self.assertRaises(ValueError):self.c.start_action("stop","unknown")
            self.c.close_attachment()
        self.c.demo=True
    def test_real_theme_persistence(self):
        self.c.demo=False
        with tempfile.TemporaryDirectory() as d, patch.object(studio,"config_dir",return_value=Path(d)):
            self.c.perform("theme",{"theme":"dark"})
            self.assertEqual((Path(d)/"studio-theme.txt").read_text().strip(),"dark")
        self.c.demo=True

if __name__=="__main__":unittest.main(verbosity=2)
