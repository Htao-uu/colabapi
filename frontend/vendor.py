"""Export local vendor files from npm-ci locked dependencies; no CDN."""
from pathlib import Path
import json,re,shutil
root=Path(__file__).resolve().parent
web=root.parent/"colabapi/web"
modules=root/"node_modules"
for src,dst in [
 ("@xterm/xterm/lib/xterm.js","xterm.js"),
 ("@xterm/xterm/css/xterm.css","xterm.css"),
 ("@xterm/addon-fit/lib/addon-fit.js","fit.js")]:
    shutil.copyfile(modules/src,web/dst)
for src,name in [("@xterm/xterm","xterm"),("@xterm/addon-fit","xterm-fit"),("lucide-static","lucide"),("tailwindcss","tailwind")]:
    out=root/"licenses";out.mkdir(exist_ok=True)
    shutil.copyfile(modules/src/"LICENSE",out/(name+"-LICENSE"))
    shutil.copyfile(modules/src/"LICENSE",web/(name+"-LICENSE"))
html=(web/"index.html").read_text()
names=set(re.findall(r'data-icon="([^"]+)"',html))|{"sun","moon","cloud","terminal","check","circle-alert"}
icons={n:(modules/"lucide-static/icons"/(n+".svg")).read_text() for n in sorted(names)}
(web/"icons.js").write_text("window.ICONS="+json.dumps(icons)+";\n")
