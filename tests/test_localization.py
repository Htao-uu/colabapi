"""Offline localization checks: no Google login or runtime allocation."""
import json
import os
import string
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import pyte
from click.testing import CliRunner
from colabapi import i18n, gui, timing, termview, runtime
from colabapi.cli import cli


class LocaleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conf = Path(self.tmp.name)
        self.patcher = patch.object(i18n, "config_dir", return_value=self.conf)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.env = patch.dict(os.environ, {}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        os.environ.pop("COLABAPI_LANGUAGE", None)
        i18n._catalogs = {}
        i18n._current = None

    def test_defaults_and_persistence(self):
        self.assertEqual(i18n.current_language(), "zh-CN")
        self.assertEqual(i18n.tr("Sign out"), "退出登录")
        i18n.set_language("en")
        i18n._current = None
        self.assertEqual(i18n.current_language(), "en")
        self.assertEqual(i18n.tr("Sign out"), "Sign out")
        self.assertEqual((self.conf / "language.txt").read_text().strip(), "en")

    def test_external_catalog_and_fallback(self):
        local = self.conf / "locales"
        local.mkdir()
        (local / "xx-test.json").write_text(json.dumps({"name":"Test", "messages":{"Sign out":"EXIT", "up {0}":"bad {9}"}}))
        self.assertIn("xx-test", i18n.languages())
        i18n.set_language("xx-test", persist=False)
        self.assertEqual(i18n.tr("Sign out"), "EXIT")
        self.assertEqual(i18n.tr("Not translated"), "Not translated")
        self.assertEqual(i18n.tr("up {0}", "2m"), "up 2m")

    def test_placeholders_match(self):
        i18n.languages()
        formatter = string.Formatter()
        for key, value in i18n._catalogs["zh-CN"][1].items():
            args = lambda x: sorted((f, spec, conv) for _,f,spec,conv in formatter.parse(x) if f is not None)
            self.assertEqual(args(key), args(value), key)

    def test_runtime_commands_and_display(self):
        keys = ["cpu", "t4", "l4", "g4", "a100", "h100", "tpu-v5e", "tpu-v6e"]
        self.assertEqual([r.key for r in runtime.RUNTIMES], keys)
        self.assertEqual(runtime.get("l4").colab_flags, ("--gpu", "L4"))
        self.assertEqual(timing.human_duration(3723), "1时02分")
        i18n.set_language("en", persist=False)
        self.assertEqual(timing.human_duration(3723), "1h 02m")
        self.assertEqual(runtime.get("l4").colab_flags, ("--gpu", "L4"))

    def test_cli_in_both_languages(self):
        with patch("colabapi.cli.ensure_dirs"):
            runner = CliRunner()
            result = runner.invoke(cli, ["runtimes"])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertIn("Colab 算力类型", result.output)
            self.assertIn("L4 GPU", result.output)
            i18n.set_language("en", persist=False)
            result = runner.invoke(cli, ["runtimes"])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertIn("Colab runtimes", result.output)
            self.assertIn("L4 GPU", result.output)

    def test_connection_note(self):
        note = "connection lost — reconnecting in 3s. Your shell is still running."
        self.assertIn("3 秒后重连", i18n.translate_note(note))
        i18n.set_language("en", persist=False)
        self.assertEqual(i18n.translate_note(note), note)
        self.assertEqual(i18n.translate_note("arbitrary remote content"), "arbitrary remote content")

    def test_wide_terminal_cell(self):
        screen=pyte.Screen(8,2)
        pyte.Stream(screen).feed("中文AB")
        obj=MagicMock()
        obj.screen=screen
        obj.winfo_exists.return_value=True
        obj.text.yview.return_value=(0.0, 1.0)
        obj._tag.return_value="tag"
        termview.TerminalView._redraw(obj)
        row="".join(c.args[1] for c in obj.text.insert.call_args_list)
        self.assertTrue(row.startswith("中文AB"), repr(row))
        self.assertIn("1.4", obj.text.tag_add.call_args.args)

    def test_gui_widgets_and_switch(self):
        # Mock native Tk widgets only; exercise actual App widget construction,
        # text labels, menu switch and action wiring without a display or network.
        for lang,expected in [("zh-CN","新建实例"), ("en","New runtime")]:
            i18n.set_language(lang, persist=False)
            tk,ttk,mb=MagicMock(),MagicMock(),MagicMock()
            tf=MagicMock()
            ttk.Treeview.return_value.get_children.return_value=[]
            tk.StringVar.side_effect=lambda **kw: MagicMock()
            with patch.object(gui.App,"_icon",lambda app:setattr(app,"_logo",None)), \
                 patch.object(gui.App,"_check_states_loop"), \
                 patch.object(gui.App,"_sync_keepalive"), \
                 patch.object(gui,"_sessions",return_value=[]), \
                 patch.object(gui,"_signed_in",return_value=False), \
                 patch.object(gui.gauges,"Graphs"), \
                 patch.object(gui.gauges,"Sampler"), \
                 patch.object(termview,"TerminalView",return_value=tf):
                app=gui.App(tk,ttk,mb)
                names=[c.kwargs.get("text") for c in ttk.Button.call_args_list]
                self.assertIn(expected,names)
                self.assertIn("New runtime",app.buttons)  # stable internal ID
                self.assertEqual(len(app.buttons),7)
                with patch.object(app,"run_cli") as invoke:
                    app.new_runtime()
                    self.assertEqual(invoke.call_args.args[0],["run"])
                app.attached=None
                app._switch_language("en" if lang=="zh-CN" else "zh-CN")
                self.assertTrue(app.language_restart)
                self.assertTrue(app._closing)


if __name__ == "__main__":
    unittest.main(verbosity=2)
