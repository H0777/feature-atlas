# Feature Atlas 0.5.0 test coverage

The [validation workflow](../.github/workflows/validation.yml) runs on the release candidate branch and on manual dispatch. Select the release tag in [GitHub Actions](https://github.com/H0777/feature-atlas/actions/workflows/validation.yml) to repeat the checks. The test projects are synthetic. Agent accounts and model credentials are unnecessary for these checks.

## Platform checks

| Environment | Coverage |
| --- | --- |
| macOS 15 on Apple Silicon and Intel | Installation, sandbox, diagnostic checks, optional Dart build, synthetic suites and booking trace |
| Ubuntu 24.04 on ARM64 and x86_64 | Same checks plus unpacking, installing and launching the Linux side of the Windows bridge |
| Windows Server 2025 x86_64 | Native Markdown map tests, Arabic filenames, CRLF, junction rejection, Windows path and argument handling |
| Ubuntu 26.04 under WSL 2 on Windows Server 2025 | Windows ZIP extraction, preflight, install as a regular guest user, diagnostics, trace, impact and blind review preparation |

The engine on Windows runs inside WSL 2. The optional compiled Dart helper is separate from the Windows bundle. Check the sandbox on each target machine. The Windows test uses a server runner and does not cover individual Windows 10 or 11 desktop builds.

## Review handoffs

The automated tests check each host renderer with synthetic responses. They compare role-specific input, verify citations and keep mismatched responses pending. Atlas prepares a request and validates the reply. The host controls dispatch, isolation and model access.

The following additional client checks used the same synthetic booking design on macOS. Only the blind task was passed to each client. No original requirements or private marker appeared in its document.

| Client | Check |
| --- | --- |
| Codex CLI 0.177.3, Antigravity CLI 1.6.0, Hermes Agent 1.0.6 | Fresh CLI sessions returned model-generated reports that passed the Atlas response checks. Hermes passed on a fresh retry after Atlas rejected a mismatched review ID. |
| Claude Code 2.1.352, Gemini CLI 0.74.1, OpenCode 1.19.6 | The actual CLI clients sent the prepared task to a local HTTP test server. The server replayed a previously validated response for the same revision. Atlas validated the returned JSON. This covers transport and formatting only. |
| Generic | A manual handoff preserved the task and accepted a matching fixture response. |

For OpenCode CLI, pass the prompt on standard input to preserve the JSON exactly. The client checks do not certify provider availability, automatic tool dispatch, isolation by the host or the quality of a review. Follow the [review procedure](../feature-atlas/references/design.md) and keep failed reviews pending.

## نطاق التحقق

شملت اختبارات المحرّك macOS وLinux بمعماريتَي ARM64 وx86_64. اختبرنا خريطة Markdown مباشرة على Windows Server 2025 وشغّلنا محرّك التحليل عبر Ubuntu 26.04 داخل WSL 2. لم نختبر إصدارات سطح المكتب من Windows 10 أو 11 بشكل منفصل.

تحقّقنا من ردود نماذج فعلية في Codex وAntigravity وHermes. وفي Claude Code وGemini CLI وOpenCode اختبرنا نقل الطلب والرد عبر العملاء الفعليين وخادم محلي أعاد ردّاً مسجّلاً. هذه الاختبارات لا تثبت اتصال تلك البرامج بمزوّدي النماذج أو عزل الجلسة داخل كل مضيف.
