"""colabapi command-line interface.

colabapi wraps Google's official `colab` CLI, adding a single command, a systemd
service, a runtime picker, a live resource monitor, and session-time display.
Authentication, runtime allocation, and the interactive terminal are delegated to
Google's own tool (the ban-safe path); this module is the friendly orchestration
layer on top.
"""

from __future__ import annotations

from .i18n import tr, languages, current_language, set_language

import os
import shutil
import sys
import time

import click
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.table import Table

from . import (
    __version__, monitor as monitor_mod, persist, platform as plat,
    runtime as rt, service, shellview, terminal, timing, ui,
)
from .colabcli import ColabCLI, ColabCliNotFound, INSTALL_HINT
from .config import Config, Session, SessionStore, ensure_dirs
from .keepalive import KeepAliveSupervisor

console = Console()
colab = ColabCLI()


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _require_colab() -> None:
    if not colab.available():
        console.print(Panel.fit(INSTALL_HINT, title=tr('Missing dependency'), border_style="red"))
        raise SystemExit(1)


def _check_on_path() -> None:
    """Warn when `colabapi` is installed somewhere that is not on PATH.

    A plain `pipx install` / `pip install --user` as root drops the script into
    /root/.local/bin, which most distros do not put on root's PATH. The install
    then succeeds but `colabapi` reports "command not found", so we say exactly
    where it landed and how to fix it. Only reachable when the user invoked us by
    absolute path (otherwise, by definition, we are already on PATH).
    """
    here = os.path.dirname(os.path.abspath(sys.argv[0] or ""))
    if not here or shutil.which("colabapi"):
        console.print(tr('colabapi on PATH: [green]yes[/]'))
        return
    console.print(tr('colabapi on PATH: [yellow]no[/] (installed at {0})', here))
    fix = f'export PATH="{here}:$PATH"'
    console.print(Panel.fit(
        f"`colabapi` is not on your PATH, so the bare command will not work.\n\n"
        f"Add it for this shell:\n  {fix}\n\n"
        f"Make it permanent:\n  echo '{fix}' >> ~/.bashrc\n\n"
        f"Or reinstall system-wide (recommended as root):\n"
        f"  pipx install --global --force colabapi",
        title=tr('Not on PATH'), border_style="yellow"))


def _session_label(s: Session) -> str:
    line = timing.session_line(s.started_at, s.max_lifetime_hours) if s.started_at else ""
    return f"{s.name}  [{s.runtime}]  {line}".rstrip()


def _pick_session(action: str, name: str | None = None) -> Session:
    """Resolve which session to act on: by explicit name, the only one, or a picker."""
    store = SessionStore.load()
    active = store.active()
    if not active:
        console.print(tr('[red]No active runtime.[/] Start one with [bold]colabapi run[/].'))
        raise SystemExit(1)
    if name:
        s = store.get(name)
        if not s:
            console.print(tr("[red]No session named '{0}'.[/] Known: {1}", name, ', '.join((x.name for x in active)) or '(none)'))
            raise SystemExit(1)
    elif len(active) == 1:
        s = active[0]
    else:
        s = ui.select(active, title=tr('Select a session to {0}:', tr(action)), to_label=_session_label)
        if s is None:
            console.print(tr('[dim]Cancelled.[/]'))
            raise SystemExit(0)
    colab.session = s.name  # target this exact session for all follow-up calls
    return s


def _default_session_name() -> str:
    import uuid
    return "colab-" + uuid.uuid4().hex[:4]


def _sanitize_name(raw: str) -> str:
    keep = "".join(c if (c.isalnum() or c in "-_") else "-" for c in raw.strip())
    return keep.strip("-_") or _default_session_name()


def _run_remote(code: str) -> str:
    res = colab.exec_code(code)
    return res.stdout if res.stdout.strip() else res.stderr


def _max_lifetime_for(runtime_key: str) -> float:
    r = rt.get(runtime_key)
    if r and r.tier in ("pro", "pro+", "paid"):
        return 24.0
    return 12.0


def _expired_reason(s: Session, c: ColabCLI | None = None) -> str | None:
    """Why this session looks expired, or None if it still answers.

    A session in colabapi's store can be long dead on Colab's side (idle
    timeout, lifetime cap, quota) while the store happily lists it as active.
    Checks in order of cost:

    1. Past the lifetime cap: no network needed.
    2. Google's own session store: their CLI removes a session it finds lost
       ("appears to be lost (404/401). Cleaning up."), so a name colabapi has
       and Google's store lacks means the runtime is gone. A local file read.
    3. `colab status` -- and its TEXT, not just its exit code: verified against
       a real dead session, `colab status` prints "Session 'x' not found." and
       exits 0, so anyone trusting the exit code declares a corpse healthy.

    An auth-shaped failure is deliberately NOT read as expiry: a signed-out
    user's sessions may all be alive, and telling them to `stop` everything
    would have them destroy healthy runtimes.
    """
    rem = timing.remaining(s.started_at, s.max_lifetime_hours)
    if rem is not None and rem <= 0:
        return tr("it is past Colab's max lifetime cap")

    known = _colab_knows(s.name or "")
    if known is False:
        return tr('Colab no longer has this session (it ended or was cleaned up)')

    c = c or colab
    if not c.available():
        return None
    try:
        res = c.status()
    except Exception:  # noqa: BLE001 -- a timed-out probe reads as unreachable
        return tr('the runtime did not answer the status check')
    low = res.text.lower()
    if "not found" in low or "lost" in low or "404" in low:
        return tr('Colab reports the session is gone')
    if res.ok:
        return None
    if any(w in low for w in ("auth", "login", "credential", "sign in")):
        return None
    first = res.text.strip().splitlines()[0].strip() if res.text.strip() else ""
    return tr('the runtime no longer answers ({0})', first) if first else tr('the runtime no longer answers')


def _colab_knows(name: str) -> bool | None:
    """Does Google's CLI still have `name` in its session store?

    None means "could not read the store", which callers must treat as
    "cannot tell", never as expired.
    """
    try:
        from colab_cli.state import StateStore

        from .keepalive import CONFIG_ENV

        return StateStore(os.environ.get(CONFIG_ENV) or None).get(name) is not None
    except Exception:  # noqa: BLE001
        return None


def _print_expired(name: str, reason: str) -> None:
    console.print(tr("[red]Session '{0}' has expired[/] - {1}.", name, reason))
    console.print(tr('It is only a stale entry now. Remove it with: [bold]colabapi stop {0}[/]', name))


def _session_states(sessions: list[Session]) -> dict[str, str | None]:
    """name -> expired reason (None = answering), all sessions checked at once.

    Parallel because `sessions` is a listing command: three sessions probed one
    after another would make a table take ten-plus seconds to print.
    """
    from concurrent.futures import ThreadPoolExecutor

    def check(s: Session) -> tuple[str, str | None]:
        c = ColabCLI()
        c.session = s.name
        return s.name or "", _expired_reason(s, c)

    with ThreadPoolExecutor(max_workers=min(len(sessions), 8) or 1) as pool:
        return dict(pool.map(check, sessions))


# --------------------------------------------------------------------------- #
# group
# --------------------------------------------------------------------------- #
@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="colabapi")
def cli() -> None:
    """Run and reach a persistent Google Colab runtime from your own terminal.

    colabapi never handles your Google password. It drives Google's official
    `colab` CLI: you sign in through Google's own browser flow, and the runtime
    terminal comes over Google's sanctioned tunnel.
    """
    ensure_dirs()


@cli.command(name="desktop-install")
def desktop_install() -> None:
    """Install the Linux ColabAPI Studio launcher and icon."""
    from .studio import install_desktop_entry
    try:
        entry=install_desktop_entry()
    except (RuntimeError,OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    console.print(tr("Desktop application shortcut installed: {0}", entry))

@cli.command(name="language")
@click.argument("code", required=False)
def language_cmd(code: str | None) -> None:
    """List available UI languages or set one (e.g. en or zh-CN)."""
    if code is None:
        for k, label in languages().items():
            console.print(("✓ " if k == current_language() else "  ") + k + "  " + label)
        return
    if code not in languages():
        raise click.BadParameter(tr("Unknown language: {0}", code))
    set_language(code)
    console.print(tr("Language set to {0}.", languages()[code]))


# --------------------------------------------------------------------------- #
# login
# --------------------------------------------------------------------------- #
@cli.command()
def login() -> None:
    """Sign in to Colab through Google's browser flow (no password asked)."""
    _require_colab()
    console.print(Panel.fit(
        tr("colabapi hands off to Google's official sign-in.\n\nIf this is your first sign-in, a browser window opens for [bold]Google's\nown login[/] (including any 2FA or device checks). [bold]Your password\nnever touches colabapi.[/] If you're already signed in, this just lists\nyour sessions."),
        title=tr('Sign in to Colab'), border_style="cyan"))
    code = colab.login()
    if code == 0:
        console.print(tr('[green]Signed in.[/] Next: [bold]colabapi run[/]'))
    else:
        console.print(tr('[yellow]Sign-in exited with code {0}.[/] Try again or run [bold]colabapi doctor[/].', code))


# --------------------------------------------------------------------------- #
# logout
# --------------------------------------------------------------------------- #
@cli.command()
def logout() -> None:
    """Sign out of Google and forget every session, so you can start over.

    Google's CLI caches its OAuth token at ~/.config/colab-cli/token.json (the
    same literal path on every platform, Windows included, because Google
    hardcodes it via expanduser). Removing that file is what actually signs the
    user out; we also drop Google's session list and colabapi's own bookkeeping
    so `sessions` and `shell` start from a clean slate. The OAuth *client*
    config (~/.colab-cli-oauth-config.json) is deliberately left alone: it holds
    no credentials, and deleting it would break the next login.
    """
    removed = False

    # Google's credential cache and session list. expanduser, not config_dir():
    # these paths belong to Google's CLI, and it puts them under ~/.config on
    # every platform.
    for fname in ("token.json", "sessions.json"):
        path = os.path.expanduser(os.path.join("~", ".config", "colab-cli", fname))
        try:
            if os.path.exists(path):
                os.remove(path)
                removed = True
        except OSError as exc:
            console.print(tr('[yellow]Could not remove {0}:[/] {1}', path, exc))

    # colabapi's own session registry (the store behind `sessions` / `shell`).
    try:
        store = SessionStore.load()
        if store.sessions:
            store.sessions = []
            store.save()
            removed = True
    except Exception:  # noqa: BLE001 -- a corrupt store must not block signing out
        try:
            from .config import SESSIONS_FILE
            SESSIONS_FILE.unlink(missing_ok=True)
        except OSError:
            pass

    if removed:
        console.print(tr('[green]Signed out of Google.[/] Run [bold]colabapi login[/] to sign in again.'))
        console.print(tr("[dim]Any runtimes still allocated on Colab's side keep running until Colab's timers end them.[/]"))
    else:
        console.print(tr('You are already signed out.'))


# --------------------------------------------------------------------------- #
# ui
# --------------------------------------------------------------------------- #
# Named explicitly: the function cannot be called `ui` without shadowing the
# `ui` picker module imported at the top of this file.
@cli.command(name="ui")
@click.option("--classic", is_flag=True, help="Open the original Tkinter interface.")
@click.option("--browser", is_flag=True, help="Use the default browser instead of a desktop window.")
@click.option("--demo", is_flag=True, help="Read-only example data; never allocates a runtime.")
@click.option("--headless", is_flag=True, help="Start the local server and print its local URL.")
def ui_cmd(classic: bool, browser: bool, demo: bool, headless: bool) -> None:
    """Open ColabAPI Studio (or the classic Tkinter interface)."""
    if not classic:
        from . import studio
        try:
            result=studio.run(demo=demo,browser=browser,headless=headless)
        except (RuntimeError,OSError) as exc:
            raise click.ClickException(str(exc)) from exc
        raise SystemExit(result)
    try:
        from . import gui
    except ImportError:
        _tk_missing_help()
        raise SystemExit(1)
    try:
        code = gui.run()
    except gui.TkUnavailable as exc:
        _tk_missing_help(str(exc))
        raise SystemExit(1)
    except Exception as exc:  # noqa: BLE001 -- a broken display must not traceback
        console.print(tr('[red]Could not open the colabapi window:[/] {0}', exc))
        console.print(tr('[dim]All the same actions work from the command line (see `colabapi --help`).[/]'))
        raise SystemExit(1)
    raise SystemExit(code)


def _tk_missing_help(detail: str = "") -> None:
    """Explain how to get Tkinter, the one piece pip cannot install."""
    if "pyte" in detail:
        # A different missing piece entirely, and pip *can* install this one.
        # Printing the python3-tk advice here would send the user to fix
        # something that is not broken.
        console.print(Panel.fit(
            tr("The window's embedded terminal needs [bold]pyte[/], which is missing.\nIt normally installs with colabapi:\n\n  [bold]pip install pyte[/]\n\nor reinstall colabapi itself:  [bold]pipx install --force colabapi[/]"),
            title="colabapi ui", border_style="yellow"))
        return
    if "display" in detail:
        # Tkinter is fine; there is just no screen (headless box, plain ssh).
        console.print(Panel.fit(
            tr('No graphical display is reachable, so the window cannot open.\n[dim]{0}[/]\n\nRun this on a machine with a desktop session (or connect with\nX forwarding: [bold]ssh -X[/]). Every action in the window is\nalso a plain command; see [bold]colabapi --help[/].', detail),
            title="colabapi ui", border_style="yellow"))
        return
    lines = [tr('The graphical window needs Tkinter, which is part of Python itself\nbut is sometimes packaged separately.')]
    if detail:
        lines.append(f"\n[dim]{detail}[/]")
    if plat.IS_LINUX:
        lines.append(tr('\nInstall it, then retry:\n  [bold]sudo apt install python3-tk[/]   (Debian / Ubuntu / Kali)\n  [bold]sudo dnf install python3-tkinter[/]   (Fedora)'))
    else:
        lines.append(tr('\nReinstall Python from python.org with the default options\n(they include Tkinter), then retry.'))
    console.print(Panel.fit("".join(lines), title="colabapi ui", border_style="yellow"))


# --------------------------------------------------------------------------- #
# runtimes
# --------------------------------------------------------------------------- #
@cli.command()
def runtimes() -> None:
    """List Colab runtime types and which ones need a paid plan."""
    _print_runtimes()


def _print_runtimes() -> None:
    table = Table(title=tr('Colab runtimes'), header_style="bold cyan")
    table.add_column(tr('Key'))
    table.add_column(tr('Runtime'))
    table.add_column(tr('Accelerator'))
    table.add_column(tr('Availability'))
    table.add_column(tr('Notes'), style="dim")
    for r in rt.RUNTIMES:
        avail = tr('[green]available[/]') if r.free else \
            tr('[yellow]needs {0}[/] (not on a free account)', r.tier.upper())
        table.add_row(r.key, r.label, tr(r.accelerator), avail, tr(r.notes))
    console.print(table)
    console.print(tr('[dim]Free-account requests for paid runtimes are refused by Colab itself.[/]'))


# --------------------------------------------------------------------------- #
# run
# --------------------------------------------------------------------------- #
@cli.command()
@click.option("--runtime", "runtime_key", default=None, help="Runtime key (see `colabapi runtimes`).")
@click.option("--yes", is_flag=True, help="Skip confirmation prompts.")
def run(runtime_key: str | None, yes: bool) -> None:
    """Allocate a Colab runtime (delegates to `colab new`)."""
    _require_colab()
    cfg = Config.load()

    _print_runtimes()
    if not runtime_key:
        runtime_key = Prompt.ask(tr('Choose runtime'), default=cfg.default_runtime,
                                 choices=[r.key for r in rt.RUNTIMES])
    chosen = rt.get(runtime_key)
    if not chosen:
        console.print(tr("[red]Unknown runtime '{0}'.[/]", runtime_key))
        raise SystemExit(1)

    if not chosen.free and not yes:
        console.print(Panel.fit(
            tr("[yellow]{0}[/] needs [bold]{1}[/]. If your account\nisn't subscribed, Colab will refuse to allocate it.", chosen.label, chosen.tier.upper()),
            border_style="yellow"))
        if not Confirm.ask(tr('Continue anyway?'), default=False):
            raise SystemExit(0)

    # Ask the user to name this session; used as `colab new -s <name>` and for
    # every later command (shell / stop / monitor).
    store = SessionStore.load()
    suggested = _default_session_name()
    while True:
        raw = Prompt.ask(tr('Name this session'), default=suggested)
        name = _sanitize_name(raw)
        if store.get(name):
            console.print(tr("[yellow]You already have a session named '{0}'.[/] Pick another.", name))
            suggested = _default_session_name()
            continue
        break

    flags = " ".join(chosen.colab_flags)
    console.print(tr('Requesting [cyan]{0}[/] via [bold]colab new -s {1} {2}[/]…', chosen.label, name, flags))
    console.print(tr("[dim]If you're not signed in yet, a browser opens for Google's login first.[/]\n"))
    code = colab.new_runtime(chosen.colab_flags, name=name)
    if code != 0:
        console.print(tr('\n[red]colab new failed (exit {0}).[/] Run [bold]colabapi login[/] then retry, or [bold]colabapi doctor[/].', code))
        raise SystemExit(1)

    s = Session(runtime=chosen.key, started_at=time.time(),
                max_lifetime_hours=_max_lifetime_for(chosen.key), name=name)
    store.add(s)
    cfg.default_runtime = chosen.key
    cfg.save()

    console.print(tr("[green]Runtime '{0}' ready.[/] {1}", name, timing.session_line(s.started_at, s.max_lifetime_hours)))
    console.print(tr('\nNow: [bold]colabapi shell[/] · [bold]colabapi monitor[/] · [bold]colabapi stop {0}[/]', name))
    console.print(tr('[dim]Tip: `colabapi service install` restarts the keep-alive after a logout or reboot, so the session survives your machine sleeping.[/]'))
    console.print(f"[dim]{persist.detach_hint(name)}[/]")


# --------------------------------------------------------------------------- #
# shell / repl
# --------------------------------------------------------------------------- #
@cli.command()
@click.argument("name", required=False)
def shell(name: str | None) -> None:
    """Open a terminal on a session, with a live monitor on top.

    With no NAME and several sessions active, an arrow-key picker appears.
    """
    _require_colab()
    s = _pick_session("open a shell on", name)
    # Check before opening: connecting a full split layout to a dead runtime
    # shows an instant "[exited]" and reads like colabapi is broken. Saying
    # "expired, run stop" up front is both faster and honest.
    console.print(tr("[dim]Checking that '{0}' is reachable…[/]", s.name))
    reason = _expired_reason(s)
    if reason:
        _print_expired(s.name, reason)
        raise SystemExit(1)
    shellview.open_shell(colab, s.name)
    # The closing line used to be an unconditional "still running", which is
    # exactly what a user staring at a dead session must not be told.
    reason = _expired_reason(s)
    if reason:
        _print_expired(s.name, reason)
    else:
        console.print(tr("[dim]Shell closed. Session '{0}' is still running (use `colabapi stop {1}` to end it).[/]", s.name, s.name))


@cli.command()
@click.argument("name", required=False)
def repl(name: str | None) -> None:
    """Open an interactive Python REPL on a session (`colab repl`)."""
    _require_colab()
    s = _pick_session("open a REPL on", name)
    reason = _expired_reason(s)
    if reason:
        _print_expired(s.name, reason)
        raise SystemExit(1)
    colab.repl()


# --------------------------------------------------------------------------- #
# monitor
# --------------------------------------------------------------------------- #
@cli.command()
@click.argument("name", required=False)
def monitor(name: str | None) -> None:
    """Live CPU / RAM / GPU monitor for a session (Ctrl-C to exit)."""
    _require_colab()
    s = _pick_session("monitor", name)
    reason = _expired_reason(s)
    if reason:
        _print_expired(s.name, reason)
        raise SystemExit(1)

    def line() -> str:
        return f"{s.name} · {timing.session_line(s.started_at, s.max_lifetime_hours)}"

    monitor_mod.live_monitor(_run_remote, line, interval=Config.load().monitor_interval)
    console.print(tr('[dim]Monitor closed.[/]'))


# Hidden: the resilient console that runs inside the bottom tmux pane of `shell`.
@cli.command(name="_paneconsole", hidden=True)
@click.argument("name")
def _paneconsole(name: str) -> None:
    """Internal: the reconnecting terminal for one named session (used by `shell`)."""
    raise SystemExit(terminal.open_console(name))


# Hidden: the monitor process that runs inside the top tmux pane of `shell`.
@cli.command(name="_panemonitor", hidden=True)
@click.argument("name")
def _panemonitor(name: str) -> None:
    """Internal: live monitor for a single named session (used by `shell`)."""
    colab.session = name
    s = SessionStore.load().get(name)

    def line() -> str:
        if s and s.started_at:
            return f"{name} · {timing.session_line(s.started_at, s.max_lifetime_hours)}"
        return name

    monitor_mod.live_monitor(_run_remote, line, interval=max(Config.load().monitor_interval, 2.0))


# --------------------------------------------------------------------------- #
# status
# --------------------------------------------------------------------------- #
@cli.command()
def sessions() -> None:
    """List the sessions colabapi manages, with a live reachability check."""
    active = SessionStore.load().active()
    if not active:
        console.print(tr('No active sessions. Start one with [bold]colabapi run[/].'))
        return
    console.print(tr("[dim]Checking each session's runtime…[/]"))
    states = _session_states(active)
    table = Table(title=tr('colabapi sessions'), header_style="bold cyan")
    table.add_column(tr('Name'))
    table.add_column(tr('Runtime'))
    table.add_column(tr('State'))
    table.add_column(tr('Uptime / est. remaining'))
    for s in active:
        reason = states.get(s.name or "")
        state = tr('[green]active[/]') if reason is None else tr('[red]expired[/]')
        table.add_row(s.name, s.runtime, state,
                      timing.session_line(s.started_at, s.max_lifetime_hours))
    console.print(table)
    dead = [n for n, r in states.items() if r is not None]
    if dead:
        console.print(tr('[yellow]Expired sessions are stale entries; their runtimes are gone.[/] Remove them with: [bold]colabapi stop {0}[/]', dead[0])
                      + ("" if len(dead) == 1 else tr(' (and so on for each)')))


@cli.command()
@click.argument("name", required=False)
def status(name: str | None) -> None:
    """Show a session's reachability and estimated time remaining.

    With no NAME and several sessions active, an arrow-key picker appears.
    """
    s = _pick_session("check", name)
    table = Table(show_header=False, box=None)
    table.add_row(tr('Session'), f"[cyan]{s.name}[/]")
    table.add_row(tr('Runtime'), s.runtime)
    table.add_row(tr('Uptime / est.'), timing.session_line(s.started_at, s.max_lifetime_hours))
    if colab.available():
        res = colab.status()  # colab.session already set by _pick_session
        reach = tr('[green]reachable[/]') if res.ok else tr('[red]unreachable (session may have ended)[/]')
        table.add_row(tr('colab status'), reach)
        if res.text.strip():
            table.add_row("", f"[dim]{res.text.strip().splitlines()[0]}[/]")
    if service.is_installed():
        table.add_row(tr('Service'), tr('installed'))
    console.print(Panel(table, title=tr('colabapi status'), border_style="cyan"))


# --------------------------------------------------------------------------- #
# stop
# --------------------------------------------------------------------------- #
@cli.command()
@click.argument("name", required=False)
@click.option("--keep-remote", is_flag=True,
              help="Only forget the session locally; leave the Colab runtime running.")
def stop(name: str | None, keep_remote: bool) -> None:
    """Stop a session (`colab stop`) and remove it from colabapi.

    Give a NAME (e.g. `colabapi stop my-run`), or run `colabapi stop` with no name
    to pick from an arrow-key list of active sessions.
    """
    s = _pick_session("stop", name)
    store = SessionStore.load()
    if not keep_remote and colab.available():
        console.print(tr('Stopping [cyan]{0}[/] via [bold]colab stop[/]…', s.name))
        res = colab.stop_session()  # colab.session already set by _pick_session
        if res.ok:
            console.print(tr('[green]Runtime stopped and released.[/]'))
        else:
            first = res.text.strip().splitlines()[0] if res.text.strip() else ""
            console.print(tr('[yellow]colab stop exited {0}.[/] {1}', res.returncode, first))
            console.print(tr('[dim]You can also stop it in the Colab UI (Runtime → Disconnect and delete runtime).[/]'))
    store.remove(s.name)
    console.print(tr("[green]Removed '{0}' from colabapi.[/]", s.name))


# --------------------------------------------------------------------------- #
# daemon (systemd)
# --------------------------------------------------------------------------- #
@cli.command()
@click.argument("name", required=False)
@click.option("--foreground", is_flag=True,
              help="Run blocking in this terminal (how the service and the "
                   "background process run it).")
def daemon(name: str | None, foreground: bool) -> None:
    """Toggle the keep-alive: run once to turn it on, run again to turn it off.

    The actual ping is Google's own: their CLI ships a keep-alive daemon that
    calls Colab's tunnel endpoint every 60s. The problem is that they spawn it as
    a child of your terminal, so it dies when your machine sleeps, you log out,
    or it reboots -- and the runtime then idles out for no good reason.

    This supervises that daemon and restarts it whenever it is missing (it also
    deliberately exits every 24h on its own). The supervisor runs detached in
    the background: your terminal stays free, and every active session
    (including ones you start later) is covered. Run `colabapi daemon` again to
    turn it off. The window's "Keep alive" switch is the same toggle.

    With --foreground it blocks instead, which is how the installed service
    runs it (and how the background process itself runs). There, an empty
    session list means "wait", not "exit" -- a service that exits because there
    is nothing to do yet would just be restart-looped by systemd.
    """
    _require_colab()
    if foreground:
        if name:
            _daemon_one(name)
        else:
            _daemon_all()
        return

    from . import daemonctl

    if name:
        console.print(tr("[dim]The background keep-alive covers every active session, so '{0}' is included automatically.[/]", name))

    if daemonctl.is_running():
        pid = daemonctl.stop()
        console.print(tr('[yellow]Keep-alive deactivated[/] (stopped background supervisor, pid {0}).', pid))
        console.print(tr('[dim]Runtimes keep running; without the keep-alive they can idle out. Run `colabapi daemon` to turn it back on.[/]'))
        return

    pid = daemonctl.start()
    console.print(tr('[green]Keep-alive activated.[/] It runs in the background (pid {0}) and covers every active session, including ones you start later.', pid))
    console.print(tr('[dim]Your terminal stays free. Run `colabapi daemon` again to turn it off. For keep-alive that survives reboot and logout: `colabapi service install`.[/]'))


def _daemon_one(name: str) -> None:
    """Blocking supervision of a single named session (--foreground NAME)."""
    s = _pick_session("supervise", name)
    console.print(tr("[cyan]colabapi keep-alive supervisor started for '{0}'[/]", s.name))

    sup = KeepAliveSupervisor(s.name, on_event=lambda m: console.print(f"[dim]{m}[/]"))
    sup.start()
    try:
        while True:
            if sup.gave_up:
                console.print(f"[red]{sup.health.reason}[/]")
                break
            rem = timing.remaining(s.started_at, s.max_lifetime_hours)
            if rem is not None and rem <= 0:
                # Colab's absolute lifetime cap is enforced server-side. Pinging
                # past it achieves nothing, so we stop rather than hammer it.
                console.print(tr("[yellow]Past Colab's max lifetime cap; the runtime is gone. Start a new one with `colabapi run`.[/]"))
                break
            time.sleep(15)
    except KeyboardInterrupt:
        pass
    finally:
        sup.stop()
        console.print(tr('[dim]Supervisor stopped. (The runtime itself keeps running.)[/]'))


def _daemon_all() -> None:
    """Service mode: supervise every active session, forever.

    Re-reads the session store each cycle so sessions started after the service
    (the normal order of events after a reboot) get picked up without a restart.
    A session is dropped from supervision -- but never re-added in the same
    process -- once its supervisor gives up or it passes Colab's lifetime cap;
    keying the retired set on (name, started_at) means a *new* session reusing
    the name is supervised again.
    """
    console.print(tr('[cyan]colabapi keep-alive supervisor (service mode: all sessions)[/]'))
    sups: dict[str, KeepAliveSupervisor] = {}
    retired: set[tuple[str, float | None]] = set()
    said_waiting = False
    try:
        while True:
            active = {s.name: s for s in SessionStore.load().active()}
            # Start supervising anything new.
            for sname, s in active.items():
                if sname in sups or (sname, s.started_at) in retired:
                    continue
                rem = timing.remaining(s.started_at, s.max_lifetime_hours)
                if rem is not None and rem <= 0:
                    # Past the server-side cap: pinging achieves nothing.
                    retired.add((sname, s.started_at))
                    console.print(tr("[yellow]'{0}' is past Colab's max lifetime cap; not supervising.[/]", sname))
                    continue
                sup = KeepAliveSupervisor(
                    sname, on_event=lambda m, n=sname: console.print(f"[dim][{n}] {m}[/]"))
                sup.start()
                sups[sname] = sup
                console.print(tr("[green]supervising '{0}'[/]", sname))
            # Retire what is finished.
            for sname in list(sups):
                s = active.get(sname)
                gone = s is None
                capped = (s is not None
                          and (rem := timing.remaining(s.started_at, s.max_lifetime_hours)) is not None
                          and rem <= 0)
                if gone or capped or sups[sname].gave_up:
                    if sups[sname].gave_up:
                        console.print(f"[red][{sname}] {sups[sname].health.reason}[/]")
                    elif capped:
                        console.print(tr("[yellow]'{0}' passed Colab's max lifetime cap; stopping its supervisor.[/]", sname))
                    sups[sname].stop()
                    del sups[sname]
                    if s is not None:
                        retired.add((sname, s.started_at))
            if not active and not said_waiting:
                console.print(tr('[dim]No active sessions; waiting. (`colabapi run` to start one.)[/]'))
                said_waiting = True
            elif active:
                said_waiting = False
            time.sleep(15)
    except KeyboardInterrupt:
        pass
    finally:
        for sup in sups.values():
            sup.stop()
        console.print(tr('[dim]Supervisor stopped. (Runtimes themselves keep running.)[/]'))


# --------------------------------------------------------------------------- #
# doctor / raw
# --------------------------------------------------------------------------- #
@cli.command()
def doctor() -> None:
    """Check the environment and the official `colab` CLI interface."""
    _check_on_path()

    osname = "Windows" if plat.IS_WINDOWS else ("macOS" if plat.IS_MACOS else "Linux")
    console.print(tr('platform: [cyan]{0}[/] ({1})', osname, plat.default_shell_hint()))

    ok = colab.available()
    if plat.IS_WINDOWS:
        # On Windows the `colab` binary exists but cannot run (it imports termios
        # at startup), so what matters is whether we can import and drive the
        # package in-process through our shim -- not whether the .exe is present.
        console.print(tr('google-colab-cli importable: {0}', tr('[green]yes[/]') if ok else tr('[red]no[/]')))
        console.print(tr("windows compatibility shim: [green]active[/] [dim](supplies termios/tty; Google's CLI is Linux/macOS-only)[/]"))
        if plat.supports_ansi():
            console.print(tr('ANSI colours: [green]on[/]'))
        elif not sys.stdout.isatty():
            # Piped or captured output disables colour by design; without the
            # qualifier this line reads as a fault when nothing is wrong.
            console.print(tr('ANSI colours: [yellow]unavailable[/] (output is not a terminal)'))
        else:
            console.print(tr('ANSI colours: [yellow]unavailable[/]'))
        console.print("registered in Windows: "
                      f"{'[green]是[/]' if _winreg_registered() else '[yellow]no[/] (run `colabapi register`)'}")
    else:
        console.print(
            tr('official colab CLI: ')
            + (tr('[green]found[/] at {0}', colab.path()) if ok else tr('[red]not found[/]'))
        )
    if not ok:
        console.print(Panel.fit(INSTALL_HINT, border_style="yellow"))
        return

    console.print(tr('colab version: [cyan]{0}[/]', colab.version()))
    # Surface the live `new` interface so flag drift is visible.
    help_new = colab.help_text("new")
    for flag in ("--gpu", "--tpu"):
        mark = tr('[green]present[/]') if flag in help_new else tr('[yellow]NOT found, flag mapping may need update[/]')
        console.print(f"colab new {flag}: {mark}")
    console.print(tr('service: {0}', tr('[green]installed[/]') if service.is_installed() else tr('[yellow]not installed[/]')))
    console.print(tr("[dim]If flags differ, edit colabapi/runtime.py (colab_flags); that's the single source.[/]"))


def _winreg_registered() -> bool:
    from . import winreg_install

    return winreg_install.is_registered()


# --------------------------------------------------------------------------- #
# windows registry
# --------------------------------------------------------------------------- #
@cli.command()
def register() -> None:
    """Register colabapi with Windows (Installed apps + Start menu / Win+R).

    A pipx install leaves an .exe on disk but tells Windows nothing about it, so
    colabapi never shows up in Settings -> Installed apps and cannot be launched
    from Win+R. This writes the two per-user registry keys that fix both. No
    administrator rights needed, and `colabapi unregister` reverses it.
    """
    from . import winreg_install

    if not plat.IS_WINDOWS:
        console.print(tr('[yellow]This command only applies to Windows.[/] Nothing to do.'))
        return
    try:
        exe = winreg_install.register()
    except Exception as exc:  # noqa: BLE001
        console.print(tr('[red]Could not register:[/] {0}', exc))
        raise SystemExit(1)
    console.print(tr('[green]Registered colabapi with Windows.[/] ({0})', exe))
    console.print(tr('[dim]It now appears in Settings → Installed apps, and `colabapi` works from the Start menu and Win+R.[/]'))


@cli.command()
def unregister() -> None:
    """Remove colabapi's Windows registry entries (does not uninstall the package)."""
    from . import winreg_install

    if not plat.IS_WINDOWS:
        console.print(tr('[yellow]This command only applies to Windows.[/] Nothing to do.'))
        return
    winreg_install.unregister()
    console.print(tr("[green]Removed colabapi's Windows registry entries.[/]"))
    console.print(tr('[dim]The package itself is still installed (remove it with `pipx uninstall colabapi`).[/]'))


@cli.command(context_settings={"ignore_unknown_options": True})
@click.argument("args", nargs=-1, type=click.UNPROCESSED)
def raw(args: tuple[str, ...]) -> None:
    """Passthrough to the official CLI: `colabapi raw -- new --gpu t4`."""
    _require_colab()
    raise SystemExit(colab.raw(list(args)))


# --------------------------------------------------------------------------- #
# service
# --------------------------------------------------------------------------- #
@cli.group(name="service")
def svc() -> None:
    """Install/manage the colabapi background service.

    systemd user service on Linux; a Scheduled Task on Windows.
    """


@svc.command("install")
def svc_install() -> None:
    """Install the keep-alive supervisor as a background service."""
    try:
        path = service.install(enable=True, start=False)
    except service.ServiceUnsupported as exc:
        console.print(f"[yellow]{exc}[/]")
        raise SystemExit(1)
    except Exception as exc:  # noqa: BLE001
        console.print(tr('[red]Could not install the service:[/] {0}', exc))
        raise SystemExit(1)
    console.print(tr('[green]Installed[/] {0}', path))
    console.print(tr('Start it with: [bold]{0}[/]', service.start_hint()))


@svc.command("uninstall")
def svc_uninstall() -> None:
    """Stop and remove the colabapi service."""
    try:
        service.uninstall()
    except service.ServiceUnsupported as exc:
        console.print(f"[yellow]{exc}[/]")
        raise SystemExit(1)
    console.print(tr('[green]Removed the colabapi service.[/]'))


@svc.command("status")
def svc_status() -> None:
    """Show the systemd service status."""
    console.print(service.status())


def main() -> None:
    # Windows first: when stdout is redirected, piped, or captured (a log file,
    # an IDE, CI, or the Scheduled Task the service installs), Python encodes it
    # as the legacy ANSI code page (cp1252), which cannot represent the glyphs
    # this tool prints. Force UTF-8 before Rich or anything else writes a byte;
    # errors="replace" guarantees a mangled glyph instead of a crash.
    for stream in (sys.stdout, sys.stderr):
        try:
            encoding = (stream.encoding or "").lower().replace("-", "")
            if sys.platform == "win32" or encoding != "utf8":
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            pass
    try:
        cli()
    except ColabCliNotFound as exc:
        console.print(Panel.fit(str(exc), title=tr('Missing dependency'), border_style="red"))
        sys.exit(1)
    except KeyboardInterrupt:
        console.print(tr('\n[dim]Interrupted.[/]'))
        sys.exit(130)


if __name__ == "__main__":
    main()
