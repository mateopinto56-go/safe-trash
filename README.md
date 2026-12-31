English | [Español](README.es.md)

# safe-trash

`safe-trash` moves files and folders to the trash instead of deleting them, and logs where each one came from. It is made for scripts and automated workers.

![A terminal: safe-trash moves the folder build and the file old.log to the trash, both show up there, and it refuses to move the home folder.](docs/demo.svg)

- To get something back, run `safe-trash --restore <path>` with the path it had. It moves back the last item of that path that is still in the trash, and never replaces a file.
- If you do not remember the path, `safe-trash --list` names what is still in the trash: the time (UTC) and the path it had, the last one at the end.
- It does not intercept `rm`: only what goes through `safe-trash` can be recovered. Tell your script or worker so: "use `safe-trash <path>` instead of `rm`".
- It takes paths only, not `rm` options such as `-rf`.

A second tool, `ownership-sweep`, helps you clean up old files that a worker registered as disposable.

Docs site: <https://mateopinto56-go.github.io/safe-trash/>

## Install

With [uv](https://docs.astral.sh/uv/), one command puts `safe-trash` and `ownership-sweep` on your PATH:

```sh
uv tool install git+https://github.com/mateopinto56-go/safe-trash
```

Or from a clone:

```sh
git clone https://github.com/mateopinto56-go/safe-trash.git && cd safe-trash
chmod +x bin/*
export PATH="$PWD/bin:$PATH"
```

The last line lasts as long as that terminal.

Requires bash and Python 3.8+ (standard library only).

Settings are optional: `SAFE_TRASH_DIR` is the folder where things go and `SAFE_TRASH_LOG` is the log. `examples/config.example.env` has an example with the paths of Linux.

## Example

```sh
safe-trash build/ old.log
safe-trash --list
safe-trash --restore old.log
```

The second tool, in a project of yours:

```sh
ownership-sweep register ./myproject ./myproject/tmp --owner worker-1 --kind disposable
ownership-sweep sweep ./myproject --days 7 --json proposals.json
```

Review the list in `proposals.json`. Then apply it:

```sh
ownership-sweep sweep ./myproject --days 7 --apply --only-list proposals.json
```

`build/`, `old.log` and `./myproject` are placeholders for your own paths. `sweep` only proposes disposable entries registered more than `--days` days ago: right after `register`, `--days 7` writes an empty list (`[]`) to `proposals.json` and prints nothing. To try it on something you just registered, use `--days 0` in both `sweep` commands.

## What `safe-trash` does

- It moves files or directories to the trash instead of deleting them, with unique names and a log line per item. Default log: `~/safe-trash.log` on macOS, `~/.local/share/Trash/safe-trash.log` on Linux.
- On Linux it also writes a `.trashinfo` file. If the log line or that file cannot be written, the item stays where it is.
- Symlinks are moved as links.
- `--list` reads the log, so it does not name what reached the trash in another way. It also leaves out an item with a line break, a tab or a carriage return in its name.
- It refuses `/`, `.`, `..`, empty names, `$HOME` and any folder that holds `$HOME` (also with trailing slashes).
- The home folder that the system has for your user is protected in the same way, whatever `HOME` says, and it is used when `HOME` is empty or not set, as in some scheduled jobs. If there is none either, nothing is moved.
- Names starting with `-` are handled safely. To move a file called `--list` or `--restore`, put `--` before it.
- Exit codes: `0` everything was moved, `1` something was not, `2` no path given. `--list` ends with `1` if it cannot read the log or the trash.

## What `ownership-sweep` does

Workers register what they create (`disposable` or `deliverable`). The sweep only *proposes* old disposable paths inside the project; applying needs an explicit reviewed list and goes through `safe-trash`.

## A real case

In January 2015 a user reported that, after they moved their Steam folder on Linux, [Steam deleted every file they owned](https://github.com/ValveSoftware/steam-for-linux/issues/3671), including the external drive with the backups. The script ran `rm -rf "$STEAMROOT/"*`, and with that variable empty the shell reads it as `/*`.

With `safe-trash "$STEAMROOT/"*` the shell would still expand `/*` into every top-level folder. `safe-trash` refuses the one that holds your home folder. It would try to move the others, and what it moves stays in the trash, with its original path in the log. It is a safety net, not a replacement for checking the variable: write `"${STEAMROOT:?}/"*` as well, which stops when it is empty.

## Known data-loss bugs in earlier versions

There are nine. `v0.2.1` and `v0.2.2` still have the last one, `v0.2.0` the last three and `v0.1.1` the last seven. `v0.1.0` has all of them except the one about a registration cut short: it stopped with an error there. Update to `v0.2.3` or later.

- **`safe-trash` could lose the original path.** If the log could not be written (full disk, no permission), the item was still moved to the trash and reported as trashed. The file is in the trash; only its origin is missing. On Linux, also look in the `.trashinfo` file. To list the items without a recorded origin, set both variables to your own paths (on Linux: `$HOME/.local/share/Trash/files` and `$HOME/.local/share/Trash/safe-trash.log`):

  ```sh
  trash="$HOME/.Trash" log="$HOME/safe-trash.log"
  for f in "$trash"/[0-9]*-[0-9]*-*; do grep -qF -- "${f##*/}" "$log" || printf 'no origin recorded: %s\n' "$f"; done
  ```

  If the output shows the pattern itself (`[0-9]*-…`) or `no matches found`, the trash has no such items or your terminal is not allowed to read it.

- **`ownership-sweep` could propose an old folder that held something recent or a deliverable.** Applying that list moved the whole folder to the trash. Discard lists made with an earlier version and run `sweep` again. If you already applied one, look inside the trashed folders before you empty the trash.

- **`ownership-sweep` could take files that nobody registered.** Applying a folder moved everything inside it, also what someone added or edited after it was registered, and a new file that reused a registered name was taken too. Now `register` records what is there, and `sweep` keeps anything that is not the same and says so. Entries made with an earlier version have no such record, so they are kept: register those paths again.

- **`safe-trash` could take your home folder inside another one.** It refused `$HOME` itself, but not a folder that holds it, such as `/data` when your home is `/data/users/me`. If you could write there and the trash was outside that folder, everything was moved, your home included. The same happened with `HOME` empty. Now it refuses every folder above your home.

- **Both tools could take another file when a path had `..` after a symbolic link.** `link/../x` is the `x` next to the target of the link, but they took the `x` next to the link. Look at the paths in the lists you applied and in the log.

- **`ownership-sweep` could take something that you had removed from the list.** On a disk that ignores capitals, as on most Macs, that happened when its folder was registered with other capitals (`Out` and `out/keep.txt`), or with the accent stored in another way. The file is inside that folder, in the trash.

- **`ownership-sweep` could skip a registration that followed one cut short.** If the computer stopped or the disk filled up while `register` was writing, the next registration was written on the same line and both were skipped, with a warning. If the skipped one marked a deliverable, the old folder that holds it could be proposed, and applying that list moved it to the trash. Now it is read. If you saw `skipping ledger line`, look inside the folders on the lists you applied.

- **`ownership-sweep sweep --json` could replace the ledger.** If the file given to `--json` was a `.ledger/ownership.jsonl`, or a link to it, the list was written over it with exit code 0. Every registration in it was lost, also those that protected deliverables. Now `--json` refuses any file that holds registrations, whatever its name, with exit code 2, and writes nothing. If it happened to you, register everything again, the deliverables too.

- **`safe-trash` could take your home folder if `HOME` had another value.** `v0.1.0` and `v0.1.1` only looked at `HOME`. Later versions also protect the home folder that the system has for your user, but not with the bash 5.3.20 that Homebrew installs on macOS 15. `v0.2.3` does it with that one too. On the same disk, it could only be moved if you were allowed to write in the folder that holds it, as root is. With the trash on another disk, its contents could be moved without that permission: look in the trash.

## Known limits

- Register a path when it is finished: if a worker keeps writing to it, `sweep` keeps it until you register it again, and its age counts from that moment.
- Check the contents of each folder before you apply a list; opening it in Finder can add a `.DS_Store`, which counts as a change.
- `sweep --apply` looks again right before each move: if a path changed, or anything was registered in the meantime, it is kept.
- A path registered again after the list was made is kept too, unless you wrote the list by hand as plain paths.
- A path from a list made with `v0.1.0` or `v0.1.1`, which does not say when it was registered, is kept as well.
- When something on the list is kept for these reasons, the exit code is 1. It is also 1 if `safe-trash` could not move something.
- Any other path on the list that is not moved is only reported, with the reason, and the exit code is 0: for example, it had already changed before `--apply` started, it is not registered, it is no longer there, it was registered less than `--days` days ago, or something in it was left out of the list.

`ownership-sweep` can still take something you want when:

- it was already inside the folder when the folder was registered as disposable: all of it counts as registered, whoever made it, also if it is registered only in the `.ledger` of a subproject;
- the ledger record that marks it as a deliverable or as recent is damaged: a damaged record is skipped with a warning, the other records are used, also those on the same line, and the exit code is still 0. If the damage left bytes that are not text, `sweep` stops with exit code 1. A line that starts with something else, such as one that you commented out, is skipped whole. If one of the other records registers the folder that holds it, the folder can be proposed;
- it was registered long ago and is inside a folder registered recently: registering a folder does not protect older entries inside it;
- it was edited keeping the same size and modification time, or it arrives in the instant between the check and the move.

A path that does not exist as you wrote it, such as `missing/../x`, is registered with a warning, but whatever is there, and every folder that holds it, is kept until you register it by its own path.

`safe-trash` prints `trashed:` if `mv` reports success without moving the item; the item then stays where it was. In the log, a line break in a name and a literal `\n` look the same.

## Tests

```sh
bash tests/run.sh
```

## License

MIT, see [LICENSE](LICENSE).

---

Want it set up for you? → [We install it for you](https://github.com/mateopinto56-go/agent-ops-toolkit/blob/main/docs/lo-instalamos.md?utm_source=github&utm_medium=readme&utm_campaign=safe-trash)
