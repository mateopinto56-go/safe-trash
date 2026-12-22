English | [Español](README.es.md)

# safe-trash

Recoverable deletion for scripts and automated workers, plus a small ownership ledger that lets you clean up only what a worker created.

- `bin/safe-trash`: moves files or directories to the trash instead of deleting them. Unique names, a log line per item (default log: `~/safe-trash.log` on macOS, `~/.local/share/Trash/safe-trash.log` on Linux), a `.trashinfo` file on Linux, symlinks moved as links, refuses `/`, `.`, `..`, empty names and `$HOME` (also with trailing slashes). Names starting with `-` are handled safely.
- `bin/ownership-sweep`: workers register what they create (`disposable` or `deliverable`). The sweep only *proposes* old disposable paths inside the project; applying needs an explicit reviewed list and goes through `safe-trash`.

Docs site: <https://mateopinto56-go.github.io/safe-trash/>

## Install

```sh
git clone <this repo> && cd safe-trash
chmod +x bin/*
export PATH="$PWD/bin:$PATH"
```

Requires bash and Python 3.8+ (standard library only). Configuration: see `examples/config.example.env`.

## Example

```sh
safe-trash build/ old.log
ownership-sweep register ./myproject ./myproject/tmp --owner worker-1 --kind disposable
ownership-sweep sweep ./myproject --days 7 --json proposals.json   # review the list
ownership-sweep sweep ./myproject --days 7 --apply --only-list proposals.json
```

`build/`, `old.log` and `./myproject` are placeholders for your own paths. `sweep` only proposes disposable entries registered more than `--days` days ago: right after `register`, `--days 7` writes an empty list (`[]`) to `proposals.json` and prints nothing. To try it on something you just registered, use `--days 0` in both `sweep` commands.

## Known data-loss bugs in earlier versions

`v0.1.0`, and `main` before this fix, have two bugs. Update to the latest version.

- **`safe-trash` could lose the original path.** If the log could not be written (full disk, no permission), the item was still moved to the trash and reported as trashed. The file is in the trash; only its origin is missing. On Linux, also look in the `.trashinfo` file. To list the items without a recorded origin, set both variables to your own paths:

  ```sh
  trash="$HOME/.Trash" log="$HOME/safe-trash.log"   # Linux: ~/.local/share/Trash/files and ~/.local/share/Trash/safe-trash.log
  for f in "$trash"/[0-9]*-[0-9]*-*; do grep -qF -- "${f##*/}" "$log" || printf 'no origin recorded: %s\n' "$f"; done
  ```

- **`ownership-sweep` could propose an old folder that held something recent or a deliverable.** Applying that list moved the whole folder to the trash. Discard lists made with an earlier version and run `sweep` again. If you already applied one, look inside the trashed folders before you empty the trash.

`ownership-sweep` only knows what was registered. A recent file that nobody registered still goes with its old folder, so check the contents of each folder before you apply a list.

## Tests

```sh
bash tests/run.sh
```

## License

MIT, see [LICENSE](LICENSE).

---

Want it set up for you? → [We install it for you](https://github.com/mateopinto56-go/agent-ops-toolkit/blob/main/docs/lo-instalamos.md?utm_source=github&utm_medium=readme&utm_campaign=safe-trash)
