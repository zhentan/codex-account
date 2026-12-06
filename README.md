# codex-account

Switch between named ChatGPT accounts in the Codex CLI. Each profile has its own login, settings, and session history. Select a default once and use it from your terminal or from a harness that calls `codex exec`.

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
export PATH="$HOME/.local/bin:$PATH"
```

You can also run `./codex-account` from the checkout. Existing profiles in `~/.codex-accounts` work immediately. To upgrade, pull the checkout and repeat the `install -m 755` command.

## First session

```sh
codex-account create work
codex-account use work
codex-account run login
codex-account run
```

To use another account for a single command, run `codex-account personal login` and then `codex-account personal`. A named launch creates the profile on first use. You can run profiles side by side. Changing the default applies to future launches.

## Commands

| Command | Behavior |
| --- | --- |
| `codex-account`, `ls`, `list`, `-l`, `--list` | Show each profile's sign-in status in name order. An arrow marks the selected profile. A star marks the last profile launched. |
| `create NAME` | Create an empty profile. Signing in is a separate step. |
| `use NAME` / `current` | Set or print the selected profile. |
| `run [ARGS...]` | Run the real Codex CLI with the selected profile. |
| `NAME [ARGS...]` | Run a named profile once. All remaining arguments go to Codex. |
| `-- NAME [ARGS...]` | Run any profile by name, including one named `ls`, `run`, or `use`. |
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

Configure the harness to use saved ChatGPT logins. Explicit API-key or workload-identity settings in its environment can take precedence over the saved account. [Codex automation authentication](https://developers.openai.com/codex/noninteractive)

The symlink forwards every argument to the real CLI and uses the selected profile for that process. A missing selection produces an error. For a service, configure its PATH and restart it so it receives the change. A harness configured with an absolute executable path can point directly at `$HOME/.local/share/codex-account/shims/codex`.

To undo the PATH integration, run `codex-account uninstall-shim` and remove the PATH entry from your shell or service configuration. If you chose the alias, remove its line and run `unalias codex` in the current shell. To remove the wrapper itself after uninstalling the link, remove the installed `codex-account` file. Profiles stay on disk.

## Profile storage

The wrapper sets `CODEX_HOME` for the child process, requests ChatGPT login and file-based credential storage, and delegates authentication to Codex. Credentials are stored in plaintext under the profile's private directory. Treat that directory like a password. The wrapper requires the profile root and each launched profile to be owned by you with mode `0700`. [OpenAI authentication documentation](https://developers.openai.com/codex/auth)

Selection and last use are recorded under `~/.codex-accounts`. The last-used marker tracks wrapper launches, including launches through the alias and symlink. Listing, selecting, and checking status do not count as launches. Close directly launched Codex sessions before deleting their data. The wrapper refuses deletion while one of its own sessions holds the profile open.

## Development

Run `python3 -m unittest discover -s tests` from the checkout. The tests use disposable homes and a stand-in Codex executable.

Released under the [MIT License](LICENSE).
