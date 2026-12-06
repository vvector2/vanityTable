# Scripts

## Windows shortcuts (`scripts/win/`)

Thin `.cmd` wrappers that run the PowerShell scripts in `scripts/local/` with `-ExecutionPolicy Bypass` and pass all arguments through. Use them to run the app locally, both when the user asks and to check your own changes. They work from any folder.

| Shortcut                          | Runs                                  | What it does                                                        |
| --------------------------------- | ------------------------------------- | ------------------------------------------------------------------- |
| `scripts\win\launch.cmd`          | `scripts/local/launch.ps1`            | Runs the app locally (LocalStack, Listings API, UI on port 5173). Also the `launch` entry in `.claude/launch.json` |
| `scripts\win\quickSync.cmd`       | `scripts/local/quick-sync.ps1`        | Starts a scan of one search in the running local app (`-SearchId`, `-Pages 3`, `-JobId`) |
| `scripts\win\cleanLocalDb.cmd`    | `scripts/local/clean-local-db.ps1`    | Empties all local DynamoDB tables (needs the app running). Destructive for local data: ask first |
| `scripts\win\e2e.cmd`             | `scripts/local/e2e.ps1`               | End-to-end test in Docker Compose (`--headed`, `-KeepRunning`). Stop `launch` first, same ports |

- Keep the `.cmd` files to a single `powershell -File "%~dp0..\local\<script>.ps1" %*` line plus a `rem` comment. Logic goes in the `.ps1` script.
- A new local script that is run by hand gets a matching wrapper here, a row in this table and a mention in the script's help comment.
- Do not put `.cmd` files in the repository root.
- In Claude Code, start the app through `preview_start` with the `launch` configuration, not with Bash; long runs (`e2e.cmd`) go in the background.
