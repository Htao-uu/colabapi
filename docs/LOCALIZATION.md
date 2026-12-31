# 添加语言 / Adding a language

`colabapi/i18n.py` provides `tr(english_key, *format_args)`, `languages()`, `current_language()`, and `set_language(code)`.

1. Copy `docs/locale-template.json` to `colabapi/locales/<locale>.json` (for example, `ja-JP.json`).
2. Change the `name` field to the language's display name. Translate the **values** in `messages`, not the English keys. Keep all `{0}`, `{1:02d}` etc. placeholders (including conversion and format specifiers), line endings, ANSI escape sequences and Rich markup.
3. Rebuild the wheel; locale resources are automatically included. For local testing, you may also place a locale JSON under the app's per-user config folder `locales/` directory (Linux: `$XDG_CONFIG_HOME/colabapi/locales/`, default `~/.config/colabapi/locales/`; Windows: `%APPDATA%/colabapi/locales/`).
4. Restart the program then select the language from the language menu or use `colabapi language <locale>`. The preference is saved separately in `language.txt`; missing keys fall back to English.
5. Run `python tests/test_localization.py` without a live Colab connection.

Display-only localization must not change CLI argument names, API payloads, session identifiers, socket protocol frames, status parser tokens or remote shell output. Add new UI strings as calls to `tr("English source key")`; include the key/value in the Chinese catalog, and update the template. English stays the fallback/identity catalog.

An environment override `COLABAPI_LANGUAGE=en` may be used for CLI testing; an explicit language menu selection saves the user's preference. For a locale with right-to-left text or a different script, visual layout and font support still require local acceptance testing.
