# codex-account and agent-profile

Switch between named ChatGPT accounts in the Codex CLI. Each profile has its own login, settings, and session history. Select a default once and use it from your terminal or from a harness that calls `codex exec`.

V2 adds `agent-profile`. Each tool has an independent selection and optional command shim. Codex and Claude Code are bundled. Grok Build and Antigravity ADC are separately installed plugins. Authenticated multi-account isolation is experimental for all four tools. See the [support matrix and test evidence](docs/qualification.md).

```console
$ codex-account ls
   personal *  signed out
-> work        signed in

-> selected    * last used
```

## Install

You need Python 3.8 or later, a Unix environment such as Linux, macOS or WSL, and the Codex CLI on your PATH. [Codex CLI setup](https://developers.openai.com/codex/cli/)

```sh
git clone https://github.com/zhentan/codex-account.git
cd codex-account
mkdir -p "$HOME/.local/bin"
install -m 755 codex-account "$HOME/.local/bin/codex-account"
ln -s codex-account "$HOME/.local/bin/agent-profile"
export PATH="$HOME/.local/bin:$PATH"
```

From the checkout, both `./codex-account` and `./agent-profile` work directly. For a v1 upgrade, replace the existing executable at its original path with the `install` command above, then create the `agent-profile` link once. Later upgrades only need the executable replaced. The existing Codex shim, profile directories and selection file work in place. Run `codex-account current` and `agent-profile codex current` to check the shared selection.

## Use another tool

```sh
agent-profile plugin list
agent-profile claude create work
agent-profile claude use work
agent-profile claude login
agent-profile claude ls
agent-profile claude install-shim
export PATH="$HOME/.local/share/codex-account/shims:$PATH"
claude -p "Summarize this diff"
```

`agent-profile TOOL run ARGS...` runs the selected profile. `agent-profile TOOL NAME ARGS...` makes a one-off launch of an existing profile. A bare vendor command on the shim PATH always forwards its arguments to the vendor. `login` in the generic command invokes the plugin's login flow when available. The v1 spelling `codex-account login` continues to launch an existing profile literally named `login`.

```sh
agent-profile plugin add ./plugins/grok
agent-profile grok create work
agent-profile grok use work
agent-profile grok login
agent-profile grok run -p "Summarize this diff"
agent-profile plugin remove grok
```

Adding a plugin copies its manifest and optional executable status hook into your private registry. Only install code you trust: a hook runs with your user permissions when listing profiles. Removing the plugin removes its managed shim and preserves its profiles for reinstallation. The [plugin guide](docs/plugins.md) includes a minimal working example.

New tools keep each named profile in a private, uniquely named data directory under `~/.local/share/agent-profile/profiles-TOOL`. Use `agent-profile TOOL path [NAME]` to find it. Deleting and recreating a label gets a fresh path, including for Claude's directory-keyed macOS Keychain credentials. Local profile deletion does not revoke a remote account or remove external keychain entries. Close detached vendor daemons before deleting a profile.

## First session

```sh
codex-account create work
codex-account use work
codex-account run login
codex-account run
```

To use another account for a single command, create it with `codex-account create personal`, then run `codex-account personal login` and `codex-account personal`. New profiles are only created with `create NAME`; unrecognized commands or profile names fail with help instead of creating a profile. You can run profiles side by side. Changing the default applies to future launches.

## Commands

| Command | Behavior |
| --- | --- |
| `codex-account`, `ls`, `list`, `-l`, `--list` | Show each profile's sign-in status in name order. An arrow marks the selected profile. A star marks the last profile launched. |
| `create NAME` | Create an empty profile. Signing in is a separate step. |
| `use NAME` / `current` | Set or print the selected profile. |
| `run [ARGS...]` | Run the real Codex CLI with the selected profile. |
| `NAME [ARGS...]` | Run an existing named profile once. All remaining arguments go to Codex. |
| `-- NAME [ARGS...]` | Run any existing profile by name, including one named `ls`, `run`, or `use`. |
| `--pick [ARGS...]` | Choose an existing profile by number in a terminal. Standard input stays available to Codex. |
| `path [NAME]` | Print the concrete directory for the selected or named profile. |
| `delete NAME [--yes]` | Delete local login data, settings, and history. Type the name to confirm, or pass `--yes` for unattended deletion. |
| `install-shim` / `uninstall-shim` | Create or remove the optional symlink named `codex`. |

Listing checks each profile's saved login with `codex login status`. If a check fails unexpectedly, the list shows `unknown` for that profile and exits with status 1. Run `codex-account -- NAME login status` for details.

Profile names start with a lowercase ASCII letter and can contain up to 32 lowercase letters, digits, underscores, or hyphens. Deleting the selected profile clears the selection. Choose another with `use`. The upstream ChatGPT account continues to exist.

## Type just `codex`

**Interactive Bash or Zsh.** Add this alias to your shell configuration if you want `codex` to use the selected profile.

```sh
alias codex='codex-account run'
```

**Harnesses and scripts.** Install the optional symlink and put its directory first on the PATH inherited by the harness. Keep the real CLI on PATH too. Run the following after installing the wrapper and selecting a profile.

```sh
codex-account install-shim
export PATH="$HOME/.local/share/codex-account/shims:$PATH"
codex exec "Summarize this repository"
```

Configure the harness to use saved ChatGPT logins. Explicit API-key or workload-identity settings can take precedence over the saved account. The generic command refuses declared credential-environment conflicts and reports only the variable name. For v1 compatibility, the original Codex launcher and its existing `codex` shim warn and forward the environment. [Codex automation authentication](https://developers.openai.com/codex/noninteractive)

The symlink forwards every argument to the real CLI and uses the selected profile for that process. A missing selection produces an error. For a service, configure its PATH and restart it so it receives the change. A harness configured with an absolute executable path can point directly at `$HOME/.local/share/codex-account/shims/codex`.

To remove just the Codex shim, run `codex-account uninstall-shim`. Keep the shim directory on PATH while you use other tool shims. If you chose the alias, remove its line and run `unalias codex` in the current shell.

To uninstall the manager, run `agent-profile TOOL uninstall-shim` for each tool with an installed shim. Then remove the shim directory from your shell or service PATH and remove both installed entries, `agent-profile` and `codex-account`. Your profiles stay on disk.

## Profile storage

The wrapper sets `CODEX_HOME` for the child process, requests ChatGPT login and file-based credential storage, and delegates authentication to Codex. Credentials are stored in plaintext under the profile's private directory. Treat that directory like a password. The wrapper requires the profile root and each launched profile to be owned by you with mode `0700`. [OpenAI authentication documentation](https://developers.openai.com/codex/auth)

Selection and last use are recorded under `~/.codex-accounts`. The last-used marker tracks wrapper launches, including launches through the alias and symlink. Listing, selecting, and checking status do not count as launches. Close directly launched Codex sessions before deleting their data. The wrapper refuses deletion while one of its own sessions holds the profile open.

## Development

Run `python3 -m unittest discover -s tests -v` from the checkout. The tests use disposable homes and stand-in vendor executables. The [qualification guide](docs/qualification.md) also gives the real-vendor offline command and the procedure for testing two disposable accounts.

Released under the [MIT License](LICENSE).
