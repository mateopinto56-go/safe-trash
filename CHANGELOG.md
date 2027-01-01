# Changelog

What changed in each release, newest first. Versions follow [Semantic Versioning](https://semver.org).

## [v0.4.0](https://github.com/mateopinto56-go/safe-trash/releases/tag/v0.4.0) - 2027-01-01

`safe-trash --list` names what is still in the trash, for when you do not remember the path that `--restore` needs. One thing changes for scripts: to move a file called `--list` to the trash, put `--` before it.

- New: `safe-trash --list` writes one line for each item that is still in the trash, the last one at the end: the time (UTC), a tab and the path it had. It reads the log, so it does not name what reached the trash in another way. It also leaves out an item with a line break, a tab or a carriage return in its name.
- When nobody read the rest of the output (`2>&1 | head -1`), `safe-trash` stopped in the middle and the next paths stayed where they were. `ownership-sweep sweep --apply` could stop too, or say that it had failed to move something that was already in the trash. Now both go on to the end, and the exit code is the one they would have without the pipe. That includes the help and the errors of `ownership-sweep`, which ended with 120.
- `safe-trash --restore` of a file whose folder is not there gave an error of bash with a line number. Now it says that the folder has to be restored or created first.
- The page shows how to install with uv, and a short command such as `safe-trash --restore` is no longer cut in two lines on a phone.

## [v0.3.0](https://github.com/mateopinto56-go/safe-trash/releases/tag/v0.3.0) - 2026-12-31

`safe-trash --restore` moves an item back from the trash. One thing changes for scripts: to move a file called `--restore` to the trash, put `--` before it.

- `safe-trash --restore <path>` moves back the last item trashed from that path that is still in the trash. It reads the place from the log, never replaces a file, and removes the `.trashinfo` of the item. It says no, and where to look, if only a part of the item may have reached the trash, or if the path has a line break, a tab or `\n`, `\t` or `\r` in it, because the log writes those the same way. To move a file called `--restore` to the trash, put `--` before it.
- The log has the full path of the trash when `SAFE_TRASH_DIR` is a relative path. It had the relative one, which says nothing from another folder.
- A log line cut by a full disk no longer swallows the next one.
- `safe-trash` stopped with Ctrl-C in the middle of a copy to another disk now adds the "partly moved" line to the log.

## [v0.2.3](https://github.com/mateopinto56-go/safe-trash/releases/tag/v0.2.3) - 2026-12-30

- `safe-trash` protects the home folder of your user again when `HOME` has another value and bash is the 5.3.20 that Homebrew installs on macOS 15. That bash answered the wrong folder, so `HOME=/somewhere safe-trash /Users/me` tried to move your home folder to the trash. With an empty `HOME`, it stopped with an error instead of using your home folder. If the home folder of your user cannot be found out, nothing is moved now. The bash that comes with macOS is not affected. Neither is the 5.3.20 that Homebrew installs on macOS 27, nor the one of Alpine Linux.
- `ownership-sweep sweep` is an error (exit code 1) if `.ledger/ownership.jsonl` is a link into a folder that does not exist. It printed an empty list, as if nothing had been registered.

## [v0.2.2](https://github.com/mateopinto56-go/safe-trash/releases/tag/v0.2.2) - 2026-12-28

One command installs both programs, and `ownership-sweep` has clearer errors. **`ownership-sweep sweep` on a path that is not a folder, or in a project where it cannot open `.ledger`, is now an error instead of an empty list.**

- `uv tool install git+https://github.com/mateopinto56-go/safe-trash` puts `safe-trash` and `ownership-sweep` on your PATH. Using them from a clone works as before.
- The help of `ownership-sweep` no longer depends on the docstring, which is lost when uv installs the program in a folder with a long path or with spaces.
- `ownership-sweep sweep` on a project that is not a folder, such as a misspelt path, is an error (exit code 1). It printed an empty list, as for a clean project. The same happened if `.ledger` in the project was a file or a broken link and, with Python 3.14 or later, if there was no permission to open it: those are errors now too.
- `ownership-sweep` says in one line when it cannot read or write the ledger, or the ledger is not text, when it cannot write the `--json` file, and when it cannot use the project given to `register`.

## [v0.2.1](https://github.com/mateopinto56-go/safe-trash/releases/tag/v0.2.1) - 2026-12-23

Fixes two data-loss bugs in `ownership-sweep` that are still in v0.2.0, and makes it say what it leaves alone. If you use `ownership-sweep`, update. `safe-trash` itself does not change.

### What was wrong in v0.2.0

- If a registration was cut short, because the computer stopped or the disk filled up, the next one was written on the same line and both were skipped, with a warning. If the skipped one marked a deliverable, the old folder that holds it could be proposed, and applying that list moved it to the trash.
- `sweep --json` wrote the list over the ledger if you gave it a `.ledger/ownership.jsonl`, or a link to it, with exit code 0. Every registration in it was lost, also those that protected deliverables.
- `sweep --apply` could skip a path on the list in silence. With `--days 7`, a path registered again today was kept without a message and with exit code 0.
- `register` and `sweep` stopped with an error if the folder you ran them from had been deleted, also with absolute paths.

### What changes

- A registration that follows one cut short is read, so what it registers as disposable can be proposed again. The damaged one is still skipped, and the warning is now `skipping a damaged record on ledger line N`.
- `sweep --json` refuses any file that holds registrations, whatever its name, with exit code 2, and writes nothing. If it cannot read a file that is already there, it stops with exit code 1 and leaves it as it was.
- Every path on the list that is not applied is now named on stderr with the reason. Items on the list that have no path are reported too.
- The exit code of `sweep --apply` is 1 if a path on the list was registered again and is still there, with any `--days`, unless you wrote the list by hand as plain paths. The exception in the v0.2.0 notes is gone. It is also 1 if a path that is still there comes from a list made by v0.1.0 or v0.1.1, which does not say when it was registered.
- If the folder you run it from has been deleted, absolute paths work. A relative path stops with a clear message and exit code 1.
- Known limit: if the damaged record is the one that marks a deliverable, and the next one on the same line registers the folder that holds it, that folder can now be proposed. v0.2.0 skipped both. The warning about the damaged record is still there: look inside the folder before you apply the list.

### What you need to do

- To update, run this inside your `safe-trash` folder: `git fetch --tags && git checkout v0.2.1`
- If you saw `skipping ledger line`, look inside the folders on the lists you applied before you empty the trash.
- If you gave a ledger to `--json`, register everything again, the deliverables too.
- Otherwise, if you come from v0.2.0, there is nothing to register again, and your lists still work. If you come from v0.1.0 or v0.1.1, follow the steps in the v0.2.0 notes first.
- If a script checks the exit code: `sweep --apply` can now give 1 where v0.2.0 gave 0, and `sweep --json` gives 2 for a file with registrations.

## [v0.2.0](https://github.com/mateopinto56-go/safe-trash/releases/tag/v0.2.0) - 2026-12-23

Fixes four data-loss bugs that are present in v0.1.0 and v0.1.1. If you use `safe-trash` or `ownership-sweep`, update.

### What was wrong

- `ownership-sweep`: applying a folder moved everything inside it to the trash, including files that someone added or edited after the folder was registered. A new file that reused a registered name was taken too.
- `safe-trash` refused your home folder, but not a folder that holds it, such as `/data` when your home is `/data/users/me`. If you could write there and the trash was outside that folder, your home was moved with it. The same could happen when `HOME` was empty.
- Both tools could take another file when a path had `..` after a symbolic link. `link/../x` is the `x` next to the target of the link, but they took the `x` next to the link.
- `ownership-sweep` could take something that you had removed from the list, if its folder was registered with other capitals on a disk that ignores them, as on most Macs, or with an accent stored in another way.

### What changes

- `register` now records what is at the path. `sweep` keeps anything that is not the same as when it was registered, and says so.
- `sweep --apply` looks again right before each move. If a path changed, or something was registered in the meantime, it is kept.
- A path registered again after the list was made is kept, unless you wrote the list by hand as plain paths.
- When `sweep --apply` keeps a folder because something in it was left out of the list, it now says so. The exit code is still 0.
- A path that does not exist as you wrote it, such as `missing/../x`, is registered with a warning. Whatever is there, and every folder that holds it, is kept until you register it by its own path.
- If a path disappears at the moment `sweep` is making its proposals, it can still stop with an error, as in v0.1.1. Nothing has been moved then: run it again.
- Known limit: `ownership-sweep` now needs the folder you run it from to exist. If that folder has been deleted, `register` and `sweep` stop with an error and exit code 1, also with absolute paths; v0.1.1 worked there. Nothing is moved or registered: run it from another folder.
- `safe-trash` refuses every folder above your home folder, with exit code 1. A symlink to one of them is still moved as a link.
- The home folder that the system has for your user is protected whatever `HOME` says. It is used when `HOME` is empty or not set, so a scheduled job without `HOME` works now.
- On Linux, if the `.trashinfo` file cannot be written, the item stays where it is and the exit code is 1. Before, it was moved and the exit code was 0.

### What you need to do

- To update, run this inside your `safe-trash` folder: `git fetch --tags && git checkout v0.2.0`
- Register your paths again. Entries made with an earlier version have no record of their contents, so `sweep` keeps them.
- If `register` warns that a path does not exist as you wrote it, register it by its own path.
- Discard proposal lists made with an earlier version and run `sweep` again.
- If a script checks the exit code: `sweep --apply` now also exits with 1 when it keeps something that changed while it was running, or that was registered again after the list was made. The exception: with `--days` above 0, a path registered again is recent, so it is kept without a message and the exit code is 0.
- If you already applied a list with an earlier version, look inside the trashed folders before you empty the trash. If you gave either tool a path with `..` after a symbolic link, look at the log too.

What it still cannot tell apart is under "Known limits" in the README.

## [v0.1.1](https://github.com/mateopinto56-go/safe-trash/releases/tag/v0.1.1) - 2026-12-22

Fixes two data-loss bugs present in v0.1.0. Everyone should update.

- safe-trash: the original path is now written before the move. If the log cannot be written, nothing is moved and the exit code is 1. Before, the item was moved and its origin was lost.
- ownership-sweep: an old folder is no longer proposed while it holds something registered within --days, or a deliverable, except in the cases listed under "Known limits" in the README.
- ownership-sweep: a listed folder is kept if a proposal inside it was removed from the list.
- safe-trash: refuses `$HOME` when it is a symlink. A failed move is logged as "not moved" or "partly moved", with its destination.

Not fixed yet: see "Known limits" in the README. Check the contents of each folder before you apply a list.

What to do: discard proposal lists made with earlier versions and run `sweep` again. Before you empty the trash, follow "Known data-loss bugs in earlier versions" in the README.

## [v0.1.0](https://github.com/mateopinto56-go/safe-trash/releases/tag/v0.1.0) - 2026-12-11

### What's Changed
- Add Pages site and Dependabot ([#1](https://github.com/mateopinto56-go/safe-trash/pull/1))
- Percent-encode Path in .trashinfo ([#4](https://github.com/mateopinto56-go/safe-trash/pull/4))
- Add CONTRIBUTING guide ([#5](https://github.com/mateopinto56-go/safe-trash/pull/5))
- fix(safe-trash): trash the right file when a name ends in a newline ([#14](https://github.com/mateopinto56-go/safe-trash/pull/14))
- fix(safe-trash): escape tabs in the trash log destination path ([#12](https://github.com/mateopinto56-go/safe-trash/pull/12))
- chore(deps): bump actions/checkout from 4 to 7 by dependabot[bot] ([#2](https://github.com/mateopinto56-go/safe-trash/pull/2))
- docs: add FUNDING.yml and an install-for-you link ([#20](https://github.com/mateopinto56-go/safe-trash/pull/20))
