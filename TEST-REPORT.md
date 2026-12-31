# 测试与已知限制 / Validation

- Ubuntu-compatible Linux cloud, Python 3.12, colabapi 0.2.3+zh.1, official CLI 0.8.1.
- 8/8 localization regression checks passed: default/persistence, external locale resource/fallback, format placeholder consistency, runtime identifiers, bilingual CLI table, reconnect status presentation, wide CJK terminal cells and mocked Tk GUI controls/language switching.
- Official CLI doctor: detected version 0.8.1; verified GPU and TPU allocation flags; no Google account used or cloud runtime provisioned.
- Original fake-WebSocket end-to-end and reconnect tests passed. Windows registry and encoding compatibility checks passed after Unicode-output fix. Windows-specific console test skipped on Linux.
- Two upstream regression scripts still report failures reproduced in the UNMODIFIED 0.2.3 source with the same installed dependencies: graceful WebSocket close classification and tests expecting an older Google CLI console module. These are not claimed fixed by localization.
- No actual Colab VM/GPU allocation, Google sign-in, or real runtime was performed. Graphical visual testing remains pending if the test environment has no accessible display.
- No actual Windows graphical runtime was tested; cross-platform source is preserved.

## Studio 0.2.3+zh.2 — previous results

- 8/8 classic/localization tests and 6/6 new local HTTP/backend tests passed, including auth token and origin check, traversal rejection, demo never dispatches real operations, language/theme switching, output generation, exact original CLI command dispatch, theme persistence.
- Actual Chromium headless browser rendered the new HTML; verified GPU/CPU demo values, xterm terminal, changing light→dark→light, Chinese→English, CPU instance selection, and disabled demo allocation, with no page JavaScript errors. README now shows these real rendered DEMO screenshots. The demo values are examples, not measurements from a live Colab runtime.
- Build output uses locked Tailwind 3.4.17, Lucide 0.468.0, xterm.js 5.5.0/fit addon 0.10.0 locally, no network CDN dependency.
- Native pywebview packaging and real authenticated Colab operation still require actual desktop/Google account acceptance. Windows local command console fallback is retained. Prior upstream compatibility caveats remain; no claim of live GPU test.

- Linux application shortcut generation verified in an isolated config/data location. Added native GTK/WebKit wrapper (optional installed system dependencies), optional pywebview and separate Chromium app window; default does not open a regular browser tab. Native desktop window remains untested in this cloud environment.

## Studio 0.2.3+zh.3 — current results

- Localization tests: 8/8; Studio backend tests: 6/6.
- Real Chromium rendering: 900×640, 1024×700, 1250×850 and 1440×900; checked the fixed dashboard, sidebar and footer visibility, no page scrolling, language/theme switching, and pagination with seven simulated runtimes.
- Native WebKit and real Google Colab allocation were not re-tested in this environment. Sample data is not live telemetry.

