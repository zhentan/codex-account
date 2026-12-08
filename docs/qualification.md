# V2 qualification

## Support matrix

For this v2 review, live two-account verification is deferred for Codex, Claude Code, Grok Build, and Antigravity enterprise ADC. Authenticated account isolation remains experimental for all four. Antigravity consumer OAuth is unsupported.

Checked on Linux x86-64 on December 7, 2026. The CLI versions below were read from the installed binaries. The hardware-independent test suite exercises manager behavior with stand-ins. The separate Linux smoke test executes the real vendor binaries in an empty, network-isolated filesystem with no host home or user-session socket mounted.

| Mode | Implementation and offline evidence | Live identity evidence |
| --- | --- | --- |
| Codex CLI 0.174.0, ChatGPT file login | Bundled. Existing v1 home and shim preserved. The real CLI reports both empty profiles signed out, including through the v1 default list with a synthetic `CODEX_API_KEY` set. Existing v1 regressions and generic/legacy upgrade tests pass. | V2 multi-account isolation is experimental pending verification of two distinct request principals. |
| Claude Code 2.1.310, subscription login | Bundled, experimental. Sets `CLAUDE_CONFIG_DIR`. The real `claude auth status --json` reports signed out for both empty profiles. Stand-in tests cover switching during a session, scoped logout, delete/recreate, and environment conflicts. | Two-account subscription isolation and macOS Keychain behavior have not been live-tested. |
| Grok Build 1.0.5, browser login | External, experimental. Sets `GROK_HOME` and passes a distinct `--leader-socket` under each data directory. Two real offline leaders create separate sockets; after B exits, A still accepts connections. Login help works through the wrapper. No reliable offline sign-in probe has been qualified. | OAuth request principals, refresh, and live logout isolation have not been verified. |
| Antigravity CLI 1.5.25 and 1.5.26, enterprise ADC | External, experimental. `AGY_ADC_AUTH=true` and a profile-specific `GOOGLE_APPLICATION_CREDENTIALS` path. Missing or insecure configuration prevents launch. On each version, two concurrent `agy -p` processes exited 1 with deliberately invalid configurations and no network. | Authenticated two-principal verification deferred. |
| Antigravity CLI 1.5.25, consumer OAuth | Unsupported. Google documents shared keyring sign-in. The installed CLI help and published reference did not establish a per-process consumer identity selector. | No consumer keyring login or logout was attempted. |

## What the vendors document

- Codex file credential storage follows `CODEX_HOME`. Environment authentication can take priority in automation. The manager's declared conflict list covers common overrides. Explicit provider configurations can also change which service handles a request. [OpenAI authentication](https://developers.openai.com/codex/auth) · [Codex automation](https://developers.openai.com/codex/noninteractive)
- Claude keys file credentials and macOS Keychain entries to the configuration directory. Its native status command distinguishes authentication methods. A signed-in status alone does not establish the principal for a particular request. [Anthropic authentication](https://code.claude.com/docs/en/authentication) · [CLI reference](https://code.claude.com/docs/en/cli-reference)
- Grok stores configuration, auth cache, and sessions under `GROK_HOME`. User-selected model credentials, external auth providers, OIDC settings, or an explicit leader-socket override can change the isolation assumptions. Unix socket paths must fit the platform's length limit. [xAI headless guide](https://github.com/xai-org/grok-build/blob/main/crates/codegen/xai-grok-pager/docs/user-guide/14-headless-mode.md) · [Authentication precedence](https://github.com/xai-org/grok-build/blob/main/crates/codegen/xai-grok-pager/docs/user-guide/02-authentication.md)
- Antigravity documents ADC enablement separately from consumer keyring login. Standard ADC looks for the file named by `GOOGLE_APPLICATION_CREDENTIALS` first. Whether a successful `agy` request and its background services consistently use that identity needs live verification. [Google Antigravity authentication](https://antigravity.google/docs/install/) · [How ADC works](https://cloud.google.com/docs/authentication/application-default-credentials)

## Reproduce the automated checks

```sh
python3 -m unittest discover -s tests -v
python3 tests/vendor_smoke.py
```

The second command requires Linux, bubblewrap with usable user namespaces, and all four native executables on PATH. It mounts the vendor binaries and checkout read-only and gives the processes a temporary home. It prints versions and result summaries. The test uses no account data and sends no model request to a vendor endpoint.

## Antigravity ADC setup for a future live trial

Install `plugins/agy-adc`, create a profile with `agent-profile agy-adc create trial-a`, and print its directory with `agent-profile agy-adc path trial-a`. Have the test environment provision an appropriate ADC configuration as `adc.json` there with mode 0600. Never commit it. Supply any required quota project or location for the intended workspace. The manager does not provision Google identities, run a global gcloud login, or implement consumer OAuth logout. Other local Antigravity state can still be shared.

## Live two-account procedure

Run each supported sign-in mode separately, using two disposable accounts or independently auditable principals and an isolated OS test user. Native keyrings and background services can persist across changes to the shell environment.

1. Create profiles `a` and `b` and authenticate through the vendor in each. For ADC, provision two distinct configurations. Record the expected principals privately, outside the checkout. Identify a vendor identity signal or an audit event that associates an actual request with its authenticated principal. If the evidence is unavailable, leave this test unverified.
2. Select A, launch a session through the shim, and submit a request with a fresh test correlation marker. Keep A open. Select B, start the other session through the plain vendor command, and submit a second request. For Antigravity, overlap two explicit named `-p` calls. Verify that the two request records resolve to the two expected principals. Model-generated identity text and two successful status checks are insufficient.
3. Using the disposable environment only, sign out of B by the profile-scoped method under test. Submit another request from the still-open A and verify the original principal. For ADC, remove B's test configuration or disable its test identity instead of invoking consumer logout. Verify B fails or requires sign-in and A continues. Check the default desktop login separately before claiming desktop isolation.
4. Delete B, recreate the same display name, and check that the recreated profile starts unauthenticated. Check inherited API-key/provider overrides and daemon selection; wrong-account success is a failed test. Repeat for each platform and credential backend for which support will be claimed.
5. Record CLI version, OS, auth mode, observable pass/fail outcomes, and platform limits. Keep raw audit records, account IDs, email addresses, and authentication output out of commits and PRs.
