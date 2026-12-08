# Local plugins

A plugin is a directory containing `plugin.json` and optionally one executable status hook. Here is a runnable example using the system's `printenv` utility. Save this JSON as `example/plugin.json`.

```json
{
  "schema": 1,
  "id": "example",
  "executable": "printenv",
  "env": {"EXAMPLE_PROFILE_HOME": "{profile_dir}"}
}
```

```sh
agent-profile plugin add ./example
agent-profile example create demo
agent-profile example use demo
agent-profile example run EXAMPLE_PROFILE_HOME
agent-profile example path
agent-profile plugin remove example
```

The two output paths should match. The shipped [Grok plugin](../plugins/grok/plugin.json) uses the same interface with a real sign-in command and a per-profile leader socket.

| Field | Meaning |
| --- | --- |
| `schema`, `id`, `executable` | Required. Schema is the integer 1. IDs and executable names start with a lowercase ASCII letter and allow up to 32 lowercase letters, digits, underscores, or hyphens. Registered names and manager command names are reserved. |
| `env` | Child-only string environment overrides. |
| `prepend_args` | Array of argument strings inserted before the user's arguments. Both this field and `env` accept the literal placeholder `{profile_dir}`. Arguments are passed directly without shell interpretation. |
| `login_args` | Optional vendor subcommand arguments for `agent-profile TOOL login`. With no declaration, the manager reports that login requires separate setup. |
| `conflicting_env` | Names of inherited variables whose nonempty values could override the profile identity. The generic launcher reports a conflict before starting the vendor. |
| `required_file` | A filename directly inside the profile home. Used by the ADC plugin to require a private, user-owned, regular file and refuse symlinks. The manager checks metadata only. |
| `status_hook` | Relative path of the form `bin/NAME` to an executable regular file. It receives the resolved vendor executable as its first argument, followed by the expanded fixed prefix, in the launch environment. |

Status hooks have closed stdin and a five-second timeout. Write exactly one of `signed_in`, `signed_out`, or `unknown` to stdout and exit zero. Raw diagnostics stay private. Hook failures and invalid output display `unknown` and make the list exit nonzero. A missing hook displays `status unavailable` on a configured profile. A status check must be noninteractive, avoid model requests, and disclose no credentials. Codex and Claude have built-in parsers.

Installed manifests and hooks are snapshots. To update, remove and add the plugin again, then reinstall its shim if needed. The registry is `~/.local/share/agent-profile/plugins`. Plugin removal preserves profile data. The tool does not load plugins from a project's working directory automatically.

Plugins that run `python3` use `agent-profile TOOL run` directly. The manager reserves the `python3` shim name so its own interpreter remains reachable on PATH.
