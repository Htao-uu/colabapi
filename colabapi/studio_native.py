"""Minimal Linux GTK/WebKit native window; executable with system Python.

No Colab credentials, networking logic or API implementation live in this file.
It simply renders the token-protected local UI.
"""
import sys

def bindings():
    import gi
    gi.require_version("Gtk","3.0")
    for version in ("4.1","4.0"):
        try:
            gi.require_version("WebKit2",version)
            from gi.repository import Gtk, WebKit2
            return Gtk,WebKit2
        except ValueError:continue
    raise ImportError("GTK3 WebKit2 introspection bindings are missing")

def main():
    try:Gtk,WebKit2=bindings()
    except (ImportError,ValueError):return 2
    ready=Gtk.init_check(None)
    if isinstance(ready,tuple):ready=ready[0]
    if not ready:return 3
    if len(sys.argv)==2 and sys.argv[1]=="--probe":return 0
    if len(sys.argv)!=2:return 2
    window=Gtk.Window(title="ColabAPI Studio")
    window.set_default_size(1250,850)
    window.set_size_request(900,640)
    window.connect("destroy",Gtk.main_quit)
    view=WebKit2.WebView()
    view.load_uri(sys.argv[1])
    window.add(view);window.show_all();Gtk.main()
    return 0

if __name__=="__main__":raise SystemExit(main())
