# V2 design and release gates

V2 keeps `codex-account` and adds `agent-profile`, with one independently selected profile per CLI. Installing a plugin teaches the manager how to run a tool the user already has. The design borrows asdf's per-tool plugins and command shims. Runtime installation and version selection stay with the user's existing package or version manager. [asdf plugin interface](https://asdf-vm.com/plugins/create.html)

## What using it should feel like

```sh
agent-profile claude create work
agent-profile claude use work
agent-profile claude login
agent-profile claude ls
agent-profile claude install-shim
claude -p "Summarize this diff"
```

In this example the shims directory is already first on the harness's PATH. The real CLI receives its original arguments and stdin. Selecting `personal` next affects future Claude launches. An open Claude session stays on `work`, and Codex's selection is independent. A profile name is a local label. `work` in two tools can refer to different accounts.

`codex-account ls` and `agent-profile codex ls` read the same profiles, selection, and last-used marker. Existing named launches, aliases, and installed Codex shims keep their v1 meanings. A separate generic entry point avoids taking names such as `claude` away from people who already use them as Codex profile names.

## What belongs in core

| Core owns | Each plugin describes |
| --- | --- |
| Profile creation and deletion, private paths, ownership checks, and locks | How this tool selects an isolated account for one process |
| Selected and last-used state per tool, plus consistent `ls` output | Which vendor command starts login and how to check sign-in state |
| Shim install/uninstall, real executable lookup, and transparent process execution | Executable name, fixed argument prefix, and environment changes |

The smallest first change is to extract the Codex-specific pieces of the existing script: the executable name, the two `-c` overrides, `CODEX_HOME`, and the `login status` interpretation. Leave directory ownership checks, locking, atomic selection writes, and retryable deletion in core. A status probe uses the same profile environment and executable as a launch. It must not change the last-used marker.

Preserve `~/.codex-accounts` and its current layout in place, including `.selection.json`. Use a manager-owned data directory per new tool. For tools whose keychain entries are keyed to a path, give each new profile a stable, unique directory independent of its display name. Deleting and recreating `work` must start a fresh identity. Document which local credentials survive deletion. Use the vendor's profile-scoped logout for keychain cleanup only after verifying its effect on a second account.

## Plugin interface

The implementation uses schema 1 JSON. The two bundled manifests and vendor status parsers live in the single-file launcher to preserve the existing upgrade path. External manifests use the same validation and process dispatcher. Here is the separately installed Grok adapter:

```json
{
  "schema": 1,
  "id": "grok",
  "executable": "grok",
  "env": {"GROK_HOME": "{profile_dir}"},
  "prepend_args": ["--leader-socket", "{profile_dir}/leader.sock"],
  "login_args": ["login"],
  "conflicting_env": ["XAI_API_KEY", "GROK_AUTH_PROVIDER_COMMAND", "GROK_OIDC_ISSUER", "GROK_OIDC_CLIENT_ID"]
}
```

- **Launch.** Core substitutes a small set of explicit placeholders into argument arrays and environment values, resolves the real executable, and execs it. It keeps the working directory, terminal, stdin, signals, and exit code. It skips its own shim and allows downstream managers such as asdf to resolve their tool normally.
- **Status.** Supply a bounded, noninteractive optional hook. Core runs it in the profile's launch environment and passes the resolved vendor executable and its fixed prefix as separate arguments. The hook emits one of `signed_in`, `signed_out`, or `unknown`. Core treats timeouts, invalid output, and hook errors as `unknown` and continues listing. An absent hook displays `status unavailable` as an expected capability limit. Hooks must not start login, send model requests, or emit credentials or raw auth diagnostics.
- **Account isolation.** Every supported sign-in mode needs a documented per-process selection mechanism and a two-profile test. Check inherited API keys, provider settings, and shared background services that could override the selected account. If an override makes identity ambiguous, surface it explicitly before launching. Apply any environment changes only to the child process.
- **Third-party plugins.** `agent-profile plugin add <local-directory>` installs a private snapshot of a manifest and its optional status hook. Registry operations are locked; installation uses an atomic directory rename. `plugin remove <id>` removes the tool's managed shim and registration, preserving profile data. Hooks run as the local user. Installation from Git is a possible later addition.
- **ADC review decision.** Process environment and a required private configuration file cover the first experimental ADC adapter. Additive environment overrides alone could otherwise leave ADC to fall back to machine defaults. A file-presence check establishes configuration only. An Antigravity review also suggested an external login hook; provisioning an ADC test identity remains an operator action, so schema 1 has no such hook.

## Initial tools

| Tool | First implementation | What still needs proving |
| --- | --- | --- |
| Codex (`codex`) | Keep the existing `CODEX_HOME`, file credential store, ChatGPT login mode, and `codex login status`. [OpenAI authentication](https://developers.openai.com/codex/auth) | Existing homes, selected and last-used markers, legacy shims, and all v1 command behavior survive the refactor. |
| Claude Code (`claude`) | Use `CLAUDE_CONFIG_DIR` for subscription profiles. Anthropic documents directory-scoped credential files and macOS Keychain entries. `claude auth status` provides machine-readable status. [Authentication](https://code.claude.com/docs/en/authentication) · [CLI reference](https://code.claude.com/docs/en/cli-reference) | Test two sessions, logout and recreate, and environment credentials taking precedence on Linux and macOS. |
| Grok Build (`grok`) | xAI documents `GROK_HOME` for configuration, cached login, and sessions. Start with `grok login`. [xAI headless guide](https://github.com/xai-org/grok-build/blob/main/crates/codegen/xai-grok-pager/docs/user-guide/14-headless-mode.md) · [Authentication](https://github.com/xai-org/grok-build/blob/main/crates/codegen/xai-grok-pager/docs/user-guide/02-authentication.md) | Verify leader socket and session separation across two simultaneous launches, including headless mode. Confirm a noninteractive status probe before promising sign-in reporting. |
| Antigravity CLI (`agy`) | Google documents OS-keyring sign-in shared across its CLI and other surfaces. Its CLI also supports explicit Application Default Credentials (ADC). [Google CLI authentication](https://antigravity.google/docs/cli/install/) | On local `agy 1.5.25`, top-level help exposes session settings and project selection. Neither establishes account isolation. Investigate a vendor-supported OAuth selector or an explicitly scoped ADC mode. Advertise only the mode that passes isolation tests. |

## Delivery and acceptance

1. **Extract the core with Codex as the first adapter.** Run the existing 13 CLI tests against the old entry point. Exercise the new entry point against the same v1 fixture, including an already-installed shim and concurrent sessions. Verify that upgrading the currently documented single-file installation still produces a runnable executable.
2. **Add Claude as the second adapter.** Use two disposable profiles. Launch A, select B, then prove A retains its identity, B uses its own, and logging out or deleting B leaves A usable. Repeat the launch through a real PATH shim with piped stdin. Record the CLI versions and operating systems tested.
3. **Validate the external plugin interface.** Install Grok as a separate local plugin using only the public manifest and hook contract. Run it through the same lifecycle, two-profile, shim recursion, stdin, exit-code, and status-failure tests. Fix any assumptions that required editing core before freezing schema 1.
4. **Qualify Antigravity by authentication mode.** Verify which account is active in two simultaneous sessions and what logout does to the other session and the normal desktop login. If consumer OAuth shares one keyring identity, publish that limitation and evaluate enterprise ADC separately. Apply the same qualification to future plugins.

The shared manager, bundled adapters and two local plugins are implemented. The [qualification matrix](qualification.md) is the record of actual results, including the two real concurrent Grok leader sockets and the explicitly deferred Antigravity live test. Positive authenticated request evidence is a separate gate for claiming live account isolation.
