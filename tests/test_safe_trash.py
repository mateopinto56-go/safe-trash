import json, os, platform, pwd, shutil, subprocess, sys, tempfile, time, unittest, urllib.parse
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / "bin"

class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.env = dict(os.environ, SAFE_TRASH_DIR=str(self.tmp / "trash" / "files"))

    def run_cmd(self, *args):
        return subprocess.run([str(a) for a in args], env=self.env, capture_output=True, text=True, errors="surrogateescape")

    def nobody_reads(self, *args):
        """Run it when nobody reads its output or its errors any more, as after 2>&1 | head -1."""
        r, w = os.pipe(); os.close(r)
        try: return subprocess.run([str(a) for a in args], env=self.env, stdout=w, stderr=w).returncode
        finally: os.close(w)

    def fake_tool(self, name, body):
        d = self.tmp / "fake"; d.mkdir(exist_ok=True)
        (d / name).write_text("#!/bin/sh\n" + body + "\n"); (d / name).chmod(0o755)
        return dict(self.env, PATH=f"{d}{os.pathsep}{os.environ['PATH']}")

class SafeTrash(Base):
    def test_moves_file_and_logs(self):
        f = self.tmp / "a.txt"; f.write_text("x")
        r = self.run_cmd(BIN / "safe-trash", f)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(f.exists())
        self.assertEqual(len(list((self.tmp / "trash" / "files").iterdir())), 1)
        self.assertTrue((self.tmp / "trash" / "safe-trash.log").read_text().strip())

    def test_log_folder_is_created(self):
        f = self.tmp / "a.txt"; f.write_text("x")
        self.env["SAFE_TRASH_LOG"] = str(self.tmp / "new" / "dir" / "trash.log")
        r = self.run_cmd(BIN / "safe-trash", f)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(str(f.name), Path(self.env["SAFE_TRASH_LOG"]).read_text())

    def test_unwritable_log_leaves_the_file_in_place(self):
        f = self.tmp / "a.txt"; f.write_text("x")
        self.env["SAFE_TRASH_LOG"] = str(self.tmp / "folder"); (self.tmp / "folder").mkdir()
        r = self.run_cmd(BIN / "safe-trash", f)
        self.assertEqual(r.returncode, 1, r.stdout); self.assertNotIn("trashed:", r.stdout)
        self.assertEqual(f.read_text(), "x")
        self.assertEqual(list((self.tmp / "trash" / "files").iterdir()), [])

    def test_failed_move_is_corrected_in_the_log(self):
        f = self.tmp / "a.txt"; f.write_text("x")
        self.env = self.fake_tool("mv", "exit 1")
        self.assertEqual(self.run_cmd(BIN / "safe-trash", f).returncode, 1)
        self.assertTrue(f.exists())
        lines = (self.tmp / "trash" / "safe-trash.log").read_text().splitlines()
        self.assertEqual(lines[-1].split("\t")[1:], [str(f.resolve()), "not moved: " + lines[-2].split("\t")[2]])

    def test_move_that_copied_before_failing_is_not_logged_as_not_moved(self):
        f = self.tmp / "a.txt"; f.write_text("x")
        self.env = self.fake_tool("mv", 'cp -- "$3" "$4"\nexit 1')
        self.assertEqual(self.run_cmd(BIN / "safe-trash", f).returncode, 1)
        self.assertEqual(len(list((self.tmp / "trash" / "files").iterdir())), 1)
        lines = (self.tmp / "trash" / "safe-trash.log").read_text().splitlines()
        self.assertEqual(lines[-1].split("\t")[1:], [str(f.resolve()), "partly moved, check both: " + lines[-2].split("\t")[2]])

    def test_trashing_the_log_or_its_folder_is_still_recorded(self):
        logs = self.tmp / "logs"; log = logs / "trash.log"; logs.mkdir()
        self.env["SAFE_TRASH_LOG"] = str(log)
        for item in (log, logs):
            log.write_text("")
            r = self.run_cmd(BIN / "safe-trash", item)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual([l.split("\t")[1] for l in log.read_text().splitlines()], [str(item.resolve())])

    def test_home_that_is_a_symlink_is_refused(self):
        real = self.tmp / "disk" / "home"; real.mkdir(parents=True)
        home = self.tmp / "home"; home.symlink_to(real)
        other = self.tmp / "other"; other.symlink_to(real)
        for value in (home, f"{home}//"):
            self.env["HOME"] = str(value)
            for arg in (home, f"{home}/", real):
                r = self.run_cmd(BIN / "safe-trash", arg)
                self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("refusing", r.stderr)
                self.assertTrue(home.is_symlink()); self.assertTrue(real.is_dir())
        self.assertEqual(self.run_cmd(BIN / "safe-trash", other).returncode, 0)  # another link to it is just a link

    def test_a_folder_that_holds_home_is_refused(self):
        top = self.tmp / "top"; home = top / "users" / "me"; home.mkdir(parents=True); (home / "keep").write_text("mine")
        real = self.tmp / "disk" / "home"; real.mkdir(parents=True)
        (top / "users" / "linked").symlink_to(real); (self.tmp / "way").mkdir(); (self.tmp / "way" / "in").symlink_to(top / "users")
        (self.tmp / "alias").symlink_to(self.tmp)
        cases = [(home, top), (home, top / "users"), (home, f"{top}//"), (home, f"{home}/../../../top"), (home, self.tmp / "alias" / "top"),
                 (f"{home}/", top), (f"{top}/users/../users/me", top),
                 (top / "users" / "linked", self.tmp / "disk"), (top / "users" / "linked", top),  # $HOME is a symlink: its target and the link itself
                 (self.tmp / "way" / "in" / "me", top), (self.tmp / "way" / "in" / "me", self.tmp / "way"),  # a folder on the way to it is a symlink
                 (self.tmp / "way" / "in" / "linked", top)]
        if (self.tmp / "TOP").exists(): cases.append((home, self.tmp / "TOP"))  # the disk ignores case
        for value, arg in cases:
            with self.subTest(HOME=str(value), arg=str(arg)):
                self.env["HOME"] = str(value)
                r = self.run_cmd(BIN / "safe-trash", arg)
                self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("refusing", r.stderr)
                self.assertEqual((home / "keep").read_text(), "mine"); self.assertTrue(real.is_dir()); self.assertTrue((self.tmp / "way").is_dir())

    def test_what_does_not_hold_home_is_still_moved(self):
        home = self.tmp / "top" / "me"; home.mkdir(parents=True); self.env["HOME"] = str(home)
        (self.tmp / "top" / "me2").mkdir(); (self.tmp / "to").mkdir(); (home / "old").mkdir()
        (self.tmp / "link").symlink_to(self.tmp / "top")  # only the link moves, not the folder it points to
        for path in (self.tmp / "top" / "me2", self.tmp / "to", home / "old", self.tmp / "link"):
            r = self.run_cmd(BIN / "safe-trash", path)
            self.assertEqual(r.returncode, 0, r.stderr); self.assertFalse(os.path.lexists(path)); self.assertTrue(home.is_dir())
        x = self.tmp / "x"; x.mkdir()
        for value in ("top/me", "me", "/", str(self.tmp / "no" / "home")):  # odd values of $HOME do not hang it
            with self.subTest(HOME=value):
                r = subprocess.run([str(BIN / "safe-trash"), str(x)], cwd=self.tmp if value == "top/me" else self.tmp / "top", env=dict(self.env, HOME=value), capture_output=True, text=True, timeout=20)
                if not x.exists(): x.mkdir()

    def test_the_home_folder_of_the_user_is_refused_whatever_home_says(self):
        home = Path(pwd.getpwuid(os.getuid()).pw_dir)
        if not home.is_dir() or home.resolve().parent == home.resolve(): self.skipTest("this user has no home folder")
        fake = self.tmp / "fake"; fake.mkdir(); (fake / "mv").write_text("#!/bin/sh\nexit 1\n"); (fake / "mv").chmod(0o755)  # nothing can move, even if this fails
        self.env["PATH"] = f"{fake}{os.pathsep}{os.environ['PATH']}"
        for value in ("", None, "/nonexistent", "/etc/passwd", "/usr"):  # none of them is inside the home folder, and neither is the current folder
            self.env.pop("HOME", None)
            if value is not None: self.env["HOME"] = value
            for arg in (home, *home.parents):
                with self.subTest(HOME=value, arg=str(arg)):
                    r = subprocess.run([str(BIN / "safe-trash"), str(arg)], cwd="/", env=self.env, capture_output=True, text=True)
                    self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("refusing", r.stderr); self.assertNotIn("could not move", r.stderr)

    def test_nothing_is_moved_if_the_home_folder_of_the_user_is_not_known(self):
        f = self.tmp / "a.txt"; f.write_text("x")
        r = subprocess.run(["/no/such/bash", str(BIN / "safe-trash"), str(f)], executable=shutil.which("bash"), env=dict(self.env, HOME="/usr"), capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("cannot find out the home folder", r.stderr); self.assertTrue(f.exists())

    def restore(self, *paths, cwd=None):
        return subprocess.run([str(BIN / "safe-trash"), "--restore", *map(str, paths)], cwd=cwd or self.tmp, env=self.env, capture_output=True, text=True)

    def test_restore_brings_back_what_was_trashed(self):
        d = self.tmp / "place"; d.mkdir(); names = ("with space", "-rf", "--restore", "back\\slash", "jos\u00e9", "x" * 250)
        for name in names: (d / name).write_bytes(name.encode())
        (d / "folder").mkdir(); (d / "folder" / "in").write_text("in"); (d / "link").symlink_to("no/where")
        paths = [d / name for name in (*names, "folder", "link")]
        self.assertEqual(self.run_cmd(BIN / "safe-trash", "--", *paths).returncode, 0); self.assertEqual(list(d.iterdir()), [])
        r = self.restore(*paths[:-2], f"{d}/folder/", d / "link")
        self.assertEqual((r.returncode, r.stderr), (0, "")); self.assertEqual(r.stdout.count("restored: "), len(paths))
        for name in names: self.assertEqual((d / name).read_bytes(), name.encode())
        self.assertEqual((d / "folder" / "in").read_text(), "in"); self.assertEqual(os.readlink(d / "link"), "no/where")
        self.assertEqual(list((self.tmp / "trash" / "files").iterdir()), [])

    def test_restore_takes_the_last_one_and_never_replaces_a_file(self):
        f = self.tmp / "a.txt"
        for text in ("one", "two"): f.write_text(text); self.assertEqual(self.run_cmd(BIN / "safe-trash", f).returncode, 0)
        f.write_text("three"); r = self.restore("a.txt")
        self.assertEqual(r.returncode, 1); self.assertIn("exists, not restoring over it", r.stderr); self.assertEqual(f.read_text(), "three")
        for text in ("two", "one"):
            f.unlink(); r = self.restore("a.txt"); self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual(f.read_text(), text)
        f.unlink(); r = self.restore("a.txt")
        self.assertEqual(r.returncode, 1); self.assertIn("is not where the log put it", r.stderr); self.assertIn("1 not restored", r.stderr)

    def test_restore_moves_nothing_else(self):
        f = self.tmp / "a.txt"; f.write_text("x")
        self.assertEqual(subprocess.run([str(BIN / "safe-trash"), str(f)], env=self.fake_tool("mv", "exit 1"), capture_output=True).returncode, 1)
        f.unlink(); line = (self.tmp / "trash" / "safe-trash.log").read_text().splitlines()[-1].split("\t")[2]; self.assertTrue(line.startswith("not moved: "))
        mine = self.tmp / line; mine.parent.mkdir(parents=True); mine.write_text("mine")  # a file with the name that the log line would have as a path
        r = self.restore(f); self.assertEqual(r.returncode, 1, r.stdout); self.assertEqual(mine.read_text(), "mine"); self.assertFalse(f.exists())
        self.assertEqual(self.restore().returncode, 2)

    def test_restore_does_not_guess_between_paths_that_the_log_writes_the_same(self):
        for name in ("new\nline", "new\\nline", "tab\\tcr"):
            f = self.tmp / name; f.write_text(name); self.assertEqual(self.run_cmd(BIN / "safe-trash", f).returncode, 0)
            r = self.restore(f); self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("for more than one path", r.stderr); self.assertFalse(f.exists())

    def test_restore_says_no_to_what_may_be_only_a_part(self):
        f = self.tmp / "a.txt"; f.write_text("all")
        for end, code in (("exit 1", 1), ("kill -TERM $PPID; exit 1", 130)):  # a copy to another disk that fails half way, or is stopped
            f.write_text("all"); env = self.fake_tool("mv", 'printf a > "$4"; ' + end)
            self.assertEqual(subprocess.run([str(BIN / "safe-trash"), str(f)], env=env, capture_output=True).returncode, code)
            f.unlink(); r = self.restore(f); self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("only a part", r.stderr); self.assertFalse(f.exists())

    def test_restore_is_not_done_if_mv_leaves_the_item_where_it_was(self):
        f = self.tmp / "a.txt"; f.write_text("x"); self.assertEqual(self.run_cmd(BIN / "safe-trash", f).returncode, 0)
        # another program takes the path first, with a file (mv -n exits 0 on macOS) or with a folder (mv goes into it)
        for body in ('mkdir "$4"; exec /bin/mv "$@"', 'echo other > "$4"; exit 0'):
            r = subprocess.run([str(BIN / "safe-trash"), "--restore", str(f)], env=self.fake_tool("mv", body), capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout), (1, "")); self.assertIn("check both", r.stderr); self.assertNotIn("restored: ", (self.tmp / "trash" / "safe-trash.log").read_text())
            if f.is_dir(): item = next(f.iterdir()); item.rename(self.tmp / "trash" / "files" / item.name); f.rmdir()

    def test_restore_with_a_log_whose_last_line_was_cut(self):
        f = self.tmp / "a.txt"; log = self.tmp / "trash" / "safe-trash.log"
        for text in ("one", "two"): f.write_text(text); self.assertEqual(self.run_cmd(BIN / "safe-trash", f).returncode, 0)
        log.write_text(log.read_text().rstrip("\n")); r = self.restore(f)
        self.assertEqual((r.returncode, f.read_text()), (0, "two"), r.stderr); self.assertEqual(len(log.read_text().splitlines()), 3)
        f.unlink(); files = self.tmp / "trash" / "files"; log.write_text(f"2026-12-29T00:00:00Z\t{f.resolve()}\t{files}")  # cut before the name
        r = self.restore(f); self.assertEqual(r.returncode, 1, r.stdout); self.assertTrue(files.is_dir()); self.assertFalse(f.exists())
        log.unlink(); r = self.restore(f); self.assertEqual(r.returncode, 1); self.assertIn("cannot read", r.stderr)

    def test_restore_from_another_folder_when_the_trash_is_a_relative_path(self):
        f = self.tmp / "a.txt"; f.write_text("x"); self.env.update(SAFE_TRASH_DIR="bin/files", SAFE_TRASH_LOG=str(self.tmp / "log"))
        self.assertEqual(subprocess.run([str(BIN / "safe-trash"), "a.txt"], cwd=self.tmp, env=self.env, capture_output=True).returncode, 0)
        (self.tmp / "other").mkdir(); r = self.restore(f, cwd=self.tmp / "other"); self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual(f.read_text(), "x")

    def test_restore_also_drops_the_trashinfo(self):
        f = self.tmp / "a.txt"; f.write_text("x"); files = self.tmp / "Trash" / "files"; self.env["SAFE_TRASH_DIR"] = str(files)
        self.assertEqual(self.run_cmd(BIN / "safe-trash", f).returncode, 0)
        info = files.parent / "info" / (next(files.iterdir()).name + ".trashinfo"); info.parent.mkdir(exist_ok=True); info.touch()  # macOS writes none
        self.assertEqual(self.restore(f).returncode, 0); self.assertTrue(f.exists()); self.assertFalse(info.exists())

    def test_restore_says_so_when_the_folder_is_not_there(self):
        f = self.tmp / "folder" / "a.txt"; f.parent.mkdir(); f.write_text("x")
        self.assertEqual(self.run_cmd(BIN / "safe-trash", f, f.parent).returncode, 0)
        r = self.restore(f)
        self.assertEqual((r.returncode, r.stdout), (1, "")); self.assertIn(f"the folder of {f} is not there", r.stderr); self.assertNotIn("line ", r.stderr)
        self.assertEqual(self.restore(f.parent, f).returncode, 0); self.assertEqual(f.read_text(), "x")

    def test_list_names_what_is_still_in_the_trash(self):
        show = lambda: self.run_cmd(BIN / "safe-trash", "--list")
        self.assertEqual((show().returncode, show().stdout, show().stderr), (0, "", "")); self.assertFalse((self.tmp / "trash").exists())
        d = self.tmp.resolve() / "place"; d.mkdir()
        files = [d / n for n in ("a b.txt", "back", "ca\u00f1a", "gone", "again", "not moved", "li\nne")]
        for f in files: f.write_text("x")
        self.assertEqual(self.run_cmd(BIN / "safe-trash", *files[:5], files[6]).returncode, 0)
        files[4].write_text("y"); self.assertEqual(self.run_cmd(BIN / "safe-trash", files[4]).returncode, 0)
        self.assertEqual(self.restore(files[1]).returncode, 0)
        next((self.tmp / "trash" / "files").glob("*-gone")).rename(self.tmp / "elsewhere")  # it is not in the trash any more
        self.assertEqual(subprocess.run([str(BIN / "safe-trash"), str(files[5])], env=self.fake_tool("mv", "exit 1"), capture_output=True).returncode, 1)
        r = show(); self.assertEqual((r.returncode, r.stderr), (0, ""))
        rows = [line.split("\t") for line in r.stdout.splitlines()]
        self.assertEqual([path for _, path in rows], [str(f) for f in (files[0], files[2], files[4], files[4])])
        for when, _ in rows: self.assertRegex(when, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(self.run_cmd(BIN / "safe-trash", "--list", files[0]).returncode, 2)

    @unittest.skipIf(os.geteuid() == 0, "needs a user that file permissions stop")
    def test_list_says_so_when_the_trash_cannot_be_read(self):
        f = self.tmp / "a.txt"; f.write_text("x"); self.assertEqual(self.run_cmd(BIN / "safe-trash", f).returncode, 0)
        files = self.tmp / "trash" / "files"
        for mode in (0, 0o644):  # with 644 its names can be read, but not whether they are still there
            files.chmod(mode)
            try: r = self.run_cmd(BIN / "safe-trash", "--list")
            finally: files.chmod(0o755)
            self.assertEqual((r.returncode, r.stdout), (1, "")); self.assertIn("something may be missing", r.stderr)

    @unittest.skipIf(os.geteuid() == 0, "needs a user that file permissions stop")
    def test_list_says_so_when_a_folder_above_does_not_let_it_in(self):
        self.env.update(SAFE_TRASH_DIR=str(self.tmp / "one" / "two" / "trash" / "files"))
        f = self.tmp / "a.txt"; f.write_text("x"); self.assertEqual(self.run_cmd(BIN / "safe-trash", f).returncode, 0)
        for locked in (self.tmp / "one" / "two" / "trash", self.tmp / "one"):
            locked.chmod(0)
            try: r = self.run_cmd(BIN / "safe-trash", "--list")
            finally: locked.chmod(0o755)
            self.assertEqual((r.returncode, r.stdout), (1, "")); self.assertIn(f"cannot look inside {locked}", r.stderr)
        self.assertIn(str(f), self.run_cmd(BIN / "safe-trash", "--list").stdout)

    def test_list_ends_well_when_nobody_reads_the_rest(self):
        files = [self.tmp / f"{n}.txt" for n in range(13)]
        for f in files: f.write_text("x")
        self.assertEqual(self.run_cmd(BIN / "safe-trash", *files).returncode, 0)
        self.assertEqual(self.nobody_reads(BIN / "safe-trash", "--list"), 0)
        ignored = ("bash", "-c", 'trap "" PIPE; exec "$@"', "_")  # as some launchers do
        self.assertEqual(self.nobody_reads(*ignored, BIN / "safe-trash", "--list"), 0)

    @unittest.skipUnless(os.path.exists("/dev/full"), "needs /dev/full")
    def test_list_fails_when_the_disk_is_full(self):
        f = self.tmp / "a.txt"; f.write_text("x"); self.assertEqual(self.run_cmd(BIN / "safe-trash", f).returncode, 0)
        with open("/dev/full", "w") as full: r = subprocess.run([str(BIN / "safe-trash"), "--list"], env=self.env, stdout=full, stderr=subprocess.PIPE)
        self.assertEqual(r.returncode, 1); self.assertIn(b"cannot write the list: No space left", r.stderr)

    @unittest.skipIf(os.geteuid() == 0, "needs a user that file permissions stop")
    def test_the_exit_code_is_the_same_when_nobody_reads_and_the_log_cannot_be_written(self):
        f = self.tmp / "a.txt"; f.write_text("x"); log = self.tmp / "log"; log.touch(); log.chmod(0o400); self.env["SAFE_TRASH_LOG"] = str(log)
        self.assertEqual(self.run_cmd(BIN / "safe-trash", f).returncode, 1); self.assertEqual(self.nobody_reads(BIN / "safe-trash", f), 1); self.assertTrue(f.exists())

    def test_a_file_called_list_can_still_be_moved_and_restored(self):
        work = self.tmp / "work"; work.mkdir(); (work / "--list").write_text("y")
        r = subprocess.run([str(BIN / "safe-trash"), "--", "--list"], cwd=work, env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertFalse((work / "--list").exists())
        r = self.restore("--list", cwd=work); self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual((work / "--list").read_text(), "y")

    def test_everything_is_moved_when_nobody_reads_the_output(self):
        files = [self.tmp / n for n in ("a", "b", "c")]
        for f in files: f.write_text(f.name)
        self.assertEqual(self.nobody_reads(BIN / "safe-trash", *files), 0); self.assertEqual([f.name for f in files if f.exists()], [])
        self.assertEqual(self.nobody_reads(BIN / "safe-trash", "--restore", self.tmp / "never", *files), 1)
        self.assertEqual([f.read_text() for f in files], ["a", "b", "c"])
        self.assertEqual(self.nobody_reads(BIN / "safe-trash", "--restore", files[0]), 1)  # it is there already
        self.assertEqual(self.nobody_reads(BIN / "safe-trash", files[0]), 0); self.assertEqual(self.nobody_reads(BIN / "safe-trash", "--restore", files[0]), 0)

    def test_without_home_everything_else_is_still_moved(self):
        account = Path(pwd.getpwuid(os.getuid()).pw_dir)
        for value in ("", None, "/nonexistent") if account.is_dir() else ("/nonexistent",):
            with self.subTest(HOME=value):
                self.env.pop("HOME", None)
                if value is not None: self.env["HOME"] = value
                f = self.tmp / "a.txt"; f.write_text("x")
                r = self.run_cmd(BIN / "safe-trash", f)
                self.assertEqual((r.returncode, r.stderr), (0, "")); self.assertFalse(f.exists())

    def test_symlink_target_untouched(self):
        target = self.tmp / "t.txt"; target.write_text("keep")
        link = self.tmp / "l"; link.symlink_to(target)
        self.assertEqual(self.run_cmd(BIN / "safe-trash", link).returncode, 0)
        self.assertTrue(target.exists())

    def test_missing_path_fails(self):
        self.assertEqual(self.run_cmd(BIN / "safe-trash", self.tmp / "nope").returncode, 1)

    def test_rejects_root_path(self):
        self.assertEqual(self.run_cmd(BIN / "safe-trash", "/").returncode, 1)

    @unittest.skipIf(platform.system() == "Darwin", ".trashinfo is only written on Linux")
    def test_trashinfo_path_is_percent_encoded(self):
        f = self.tmp / "50% off #1.txt"; f.write_text("x")
        self.assertEqual(self.run_cmd(BIN / "safe-trash", f).returncode, 0)
        info = next((self.tmp / "trash" / "info").glob("*.trashinfo")).read_text()
        line = next(l for l in info.splitlines() if l.startswith("Path="))
        self.assertNotIn(" ", line)
        self.assertIn("%25", line)
        self.assertEqual(urllib.parse.unquote(line[5:]), str(f.resolve()))

    @unittest.skipIf(platform.system() == "Darwin", ".trashinfo is only written on Linux")
    def test_trashinfo_encodes_non_utf8_bytes(self):
        f = self.tmp / os.fsdecode(b"bad\xff.txt"); f.write_text("x")
        self.assertEqual(self.run_cmd(BIN / "safe-trash", f).returncode, 0)
        info = next((self.tmp / "trash" / "info").glob("*.trashinfo")).read_text(errors="replace")
        self.assertIn("bad%FF.txt", info)

    def test_unwritable_trashinfo_leaves_the_file_in_place(self):
        fake = self.tmp / "fake"; fake.mkdir(); (fake / "uname").write_text("#!/bin/sh\necho Linux\n"); (fake / "uname").chmod(0o755)
        self.env["PATH"] = f"{fake}{os.pathsep}{os.environ['PATH']}"
        trash, info = self.tmp / "trash" / "files", self.tmp / "trash" / "info"
        f = self.tmp / "a.txt"; f.write_text("x")
        self.assertEqual(self.run_cmd(BIN / "safe-trash", f).returncode, 0)
        self.assertEqual([p.name + ".trashinfo" for p in trash.iterdir()], [p.name for p in info.iterdir()])
        # the info folder itself: what is written for it must not leave with it
        self.assertEqual(self.run_cmd(BIN / "safe-trash", info).returncode, 0)
        self.assertEqual([p.name.split("-")[-1] for p in info.iterdir()], ["info.trashinfo"])
        (fake / "mv").write_text("#!/bin/sh\nexit 1\n"); (fake / "mv").chmod(0o755); f.write_text("x")
        self.assertEqual(self.run_cmd(BIN / "safe-trash", f).returncode, 1); (fake / "mv").unlink()
        self.assertEqual(len(list(info.iterdir())), 1)  # none for something that never got there
        info.rename(self.tmp / "info-old"); info.write_text("not a folder"); before = sorted(trash.iterdir())
        r = self.run_cmd(BIN / "safe-trash", f)
        self.assertEqual(r.returncode, 1, r.stdout); self.assertNotIn("trashed:", r.stdout); self.assertIn(".trashinfo", r.stderr)
        self.assertEqual(f.read_text(), "x"); self.assertEqual(sorted(trash.iterdir()), before)
        self.assertIn("\tnot moved: ", (self.tmp / "trash" / "safe-trash.log").read_text().splitlines()[-1])

class Hostile(Base):
    def cwd_run(self, cwd, *args):
        return subprocess.run([str(BIN / "safe-trash"), *args], cwd=cwd, env=self.env, capture_output=True, text=True, errors="surrogateescape")

    def test_dash_name_moves_only_that_file(self):
        work = self.tmp / "work"; work.mkdir()
        (work / "-raro").write_text("x"); (work / "other").write_text("y")
        r = self.cwd_run(work, "./-raro")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(work.exists()); self.assertTrue((work / "other").exists()); self.assertFalse((work / "-raro").exists())

    def test_bare_dash_never_moves_cwd(self):
        work = self.tmp / "work"; work.mkdir(); (work / "keep").write_text("y")
        r = self.cwd_run(work, "-")
        self.assertEqual(r.returncode, 1)
        self.assertTrue((work / "keep").exists())

    def test_dash_prefixed_existing_file_after_double_dash(self):
        work = self.tmp / "work"; work.mkdir(); (work / "-x").write_text("y")
        r = self.cwd_run(work, "--", "-x")
        self.assertEqual(r.returncode, 0, r.stderr); self.assertFalse((work / "-x").exists())

    def test_name_ending_in_newline_trashes_that_file(self):
        work = self.tmp / "work"; work.mkdir()
        (work / "x").write_text("plain"); (work / "x\n").write_text("newline")
        r = self.cwd_run(work, "x\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((work / "x").exists()); self.assertFalse((work / "x\n").exists())

    def test_trailing_slash_directory(self):
        d = self.tmp / "dir"; d.mkdir(); (d / "f").write_text("x")
        self.assertEqual(self.run_cmd(BIN / "safe-trash", str(d) + "/").returncode, 0)
        self.assertFalse(d.exists())

    def test_home_with_trailing_slash_refused(self):
        home = self.tmp / "home"; home.mkdir()
        env = dict(self.env, HOME=str(home))
        r = subprocess.run([str(BIN / "safe-trash"), str(home) + "//"], env=env, capture_output=True, text=True, errors="surrogateescape")
        self.assertEqual(r.returncode, 1); self.assertTrue(home.exists())

    def test_help_prints_usage(self):
        for flag in ("--help", "-h"):
            r = self.run_cmd(BIN / "safe-trash", flag)
            self.assertEqual(r.returncode, 0, flag); self.assertIn("usage", r.stdout); self.assertIn("Exit codes: 0", r.stdout)

    def test_help_without_any_home_folder(self):
        nobody = ["unshare", "-U", "--map-user=54321", "--map-group=54321"]  # a user that the system does not know
        try: works = subprocess.run([*nobody, "true"], capture_output=True).returncode == 0
        except OSError: works = False
        if not works: self.skipTest("cannot run as an unknown user here")
        for value in ({}, {"HOME": ""}):
            env = {k: v for k, v in self.env.items() if k != "HOME"}; env.update(value)
            r = subprocess.run([*nobody, str(BIN / "safe-trash"), "--help"], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("Exit codes: 0", r.stdout)
            f = self.tmp / "a.txt"; f.write_text("x")
            r = subprocess.run([*nobody, str(BIN / "safe-trash"), str(f)], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("set HOME", r.stderr); self.assertTrue(f.exists())

    def test_bare_double_dash_is_usage_error(self):
        r = self.run_cmd(BIN / "safe-trash", "--")
        self.assertEqual(r.returncode, 2); self.assertIn("usage", r.stderr)

    def test_double_dash_then_help_trashes_that_file(self):
        work = self.tmp / "work"; work.mkdir(); (work / "--help").write_text("y")
        r = self.cwd_run(work, "--", "--help")
        self.assertEqual(r.returncode, 0, r.stderr); self.assertFalse((work / "--help").exists())

    def test_dot_dotdot_and_empty_refused(self):
        work = self.tmp / "work"; work.mkdir(); (work / "keep").write_text("y")
        for arg in (".", "..", "./", ""):
            self.assertEqual(self.cwd_run(work, arg).returncode, 1, arg)
        self.assertTrue((work / "keep").exists())

class Log(Base):
    def test_control_character_in_a_name_stays_one_line_of_three_fields(self):
        self.env["SAFE_TRASH_DIR"] = str(self.tmp / "trash" / "c\td\ne\rf")  # the trash folder is written in the log too
        for char, written in (("\n", "a\\nb"), ("\r", "a\\rb"), ("\t", "a\\tb")):
            with self.subTest(written):
                self.env["SAFE_TRASH_LOG"] = str(self.tmp / f"{written[2]}.log")
                f = self.tmp / f"a{char}b"; f.write_text("x")
                self.assertEqual(self.run_cmd(BIN / "safe-trash", f).returncode, 0)
                lines = Path(self.env["SAFE_TRASH_LOG"]).read_text().splitlines()
                self.assertEqual([len(l.split("\t")) for l in lines], [3])
                self.assertIn(written, lines[0]); self.assertIn("/c\\td\\ne\\rf/", lines[0])

    def test_cdpath_does_not_change_resolution(self):
        work = self.tmp / "work"; work.mkdir(); (work / "sub").mkdir(); (work / "sub" / "f").write_text("x")
        other = self.tmp / "other"; (other / "sub").mkdir(parents=True)
        env = dict(self.env, CDPATH=str(other))
        r = subprocess.run([str(BIN / "safe-trash"), "sub/f"], cwd=work, env=env, capture_output=True, text=True, errors="surrogateescape")
        self.assertEqual(r.returncode, 0, r.stderr); self.assertFalse((work / "sub" / "f").exists())
        self.assertNotIn(str(other), r.stdout)

class Sweep(Base):
    def test_symlink_moved_not_target(self):
        proj = self.tmp / "proj"; proj.mkdir()
        outside = self.tmp / "outside.txt"; outside.write_text("keep")
        link = proj / "link"; link.symlink_to(outside)
        self.run_cmd(BIN / "ownership-sweep", "register", proj, link, "--owner", "w", "--kind", "disposable")
        lines = (proj / ".ledger" / "ownership.jsonl").read_text().splitlines()
        e = json.loads(lines[0]); e["ts"] = time.time() - 30 * 86400
        (proj / ".ledger" / "ownership.jsonl").write_text(json.dumps(e) + "\n")
        out = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "7")
        lst = self.tmp / "l.json"; lst.write_text(out.stdout)
        self.assertEqual(self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "7", "--apply", "--only-list", lst).returncode, 0)
        self.assertFalse(link.is_symlink()); self.assertTrue(outside.exists())

    def test_register_propose_apply(self):
        proj = self.tmp / "proj"; proj.mkdir()
        old = proj / "scratch.txt"; old.write_text("x")
        keep = proj / "report.md"; keep.write_text("x")
        self.run_cmd(BIN / "ownership-sweep", "register", proj, old, "--owner", "w1", "--kind", "disposable")
        self.run_cmd(BIN / "ownership-sweep", "register", proj, keep, "--owner", "w1", "--kind", "deliverable")
        lines = (proj / ".ledger" / "ownership.jsonl").read_text().splitlines()
        e = json.loads(lines[0]); e["ts"] = time.time() - 30 * 86400
        (proj / ".ledger" / "ownership.jsonl").write_text(json.dumps(e) + "\n" + lines[1] + "\n")
        out = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "7")
        props = json.loads(out.stdout)
        self.assertEqual([Path(p["path"]).name for p in props], ["scratch.txt"])
        lst = self.tmp / "list.json"; lst.write_text(out.stdout)
        r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "7", "--apply", "--only-list", lst)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(old.exists()); self.assertTrue(keep.exists())

    def test_corrupt_ledger_line_is_skipped(self):
        proj = self.tmp / "proj"; proj.mkdir()
        old = proj / "scratch.txt"; old.write_text("x")
        self.run_cmd(BIN / "ownership-sweep", "register", proj, old, "--owner", "w", "--kind", "disposable")
        with (proj / ".ledger" / "ownership.jsonl").open("a") as fh: fh.write("{truncated\n")
        r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(json.loads(r.stdout)), 1)
        self.assertIn("skipping a damaged record on ledger line 2", r.stderr)

    def test_record_cut_short_does_not_take_the_next_one(self):
        for cut, proposed in ((1, ["s.txt"]), (20, [])):  # only the line break is missing, or part of the record too
            with self.subTest(cut=cut):
                proj = self.tmp / f"proj{cut}"; keep = proj / "out" / "keep.txt"; keep.parent.mkdir(parents=True); keep.write_text("x")
                (proj / "s.txt").write_text("x"); ledger = proj / ".ledger" / "ownership.jsonl"
                self.propose(proj, (proj / "out", "disposable"), (proj / "s.txt", "disposable"))
                ledger.write_text(ledger.read_text()[:-cut])
                self.run_cmd(BIN / "ownership-sweep", "register", proj, keep, "--owner", "w", "--kind", "deliverable")
                r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0")
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual([Path(p["path"]).name for p in json.loads(r.stdout)], proposed)
                self.assertEqual("skipping a damaged record on ledger line 2" in r.stderr, cut > 1, r.stderr)

    def test_name_that_looks_like_a_record_is_not_split(self):
        proj = self.tmp / "proj"; proj.mkdir(); ledger = proj / ".ledger" / "ownership.jsonl"
        odd, other = proj / 'a{"ts": 1}', proj / "s.txt"; odd.write_text("x"); other.write_text("x")
        self.propose(proj, (odd, "disposable")); ledger.write_text(ledger.read_text()[:-20])
        self.assertEqual([Path(p["path"]).name for p in self.propose(proj, (other, "disposable"))], ["s.txt"])
        r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0")
        self.assertEqual(r.stderr.count("skipping a damaged record on ledger line 1"), 1, r.stderr)

    def test_only_the_damaged_record_of_a_line_is_skipped(self):
        proj = self.tmp / "proj"; keep = proj / "out" / "keep.txt"; keep.parent.mkdir(parents=True); keep.write_text("x")
        ledger = proj / ".ledger" / "ownership.jsonl"
        self.propose(proj, (proj / "out", "disposable"), (keep, "deliverable"))
        folder, deliverable = ledger.read_text().splitlines()
        for text, proposed in ((deliverable + '{"t' + folder, []), (deliverable + '{"t', []), ("\0\0" + deliverable + folder, []),
                               (deliverable + "\0\0" + folder, []), ("0" + folder, []), ("null" + folder, []),
                               ("[]" + deliverable + "\n" + folder, []), ('[\n  {\n    "path": "x"\n  }\n]' + deliverable + "\n" + folder, []),  # a list was written over it
                               ("# " + folder, []), ("// " + folder, []), (folder + "  # not yet", []), (folder, ["out"])):  # commented out by hand
            with self.subTest(text[:12] + "..." + text[-12:]):
                ledger.write_text(text + "\n")
                r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0")
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual([Path(p["path"]).name for p in json.loads(r.stdout)], proposed)
                self.assertEqual("on ledger line" in r.stderr, text != folder, r.stderr)

    def test_only_list_of_plain_paths(self):
        proj = self.tmp / "proj"; proj.mkdir()
        old = proj / "scratch.txt"; old.write_text("x")
        self.run_cmd(BIN / "ownership-sweep", "register", proj, old, "--owner", "w", "--kind", "disposable")
        path = json.loads(self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0").stdout)[0]["path"]
        lst = self.tmp / "l.json"; lst.write_text(json.dumps([path]))
        r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--apply", "--only-list", lst)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("applied 1 of 1", r.stdout)
        self.assertFalse(old.exists())

    def test_only_list_bad_shape_or_missing_is_clean_error(self):
        bad = self.tmp / "bad.json"; bad.write_text("{}")
        for lst in (bad, self.tmp / "missing.json"):
            r = self.run_cmd(BIN / "ownership-sweep", "sweep", self.tmp, "--apply", "--only-list", lst)
            self.assertNotEqual(r.returncode, 0, lst); self.assertNotIn("Traceback", r.stderr)

    def test_json_output_never_replaces_the_ledger(self):
        proj = self.tmp / "proj"; proj.mkdir(); f = proj / "scratch.txt"; f.write_text("x")
        ledger = proj / ".ledger" / "ownership.jsonl"
        self.propose(proj, (f, "disposable")); before = ledger.read_text()
        soft, hard = self.tmp / "soft", self.tmp / "hard"; soft.symlink_to(ledger); os.link(ledger, hard)
        for out in (ledger, soft, hard):
            with self.subTest(out.name):
                r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--json", out)
                self.assertEqual(r.returncode, 2, r.stderr); self.assertIn("is the ledger", r.stderr)
                self.assertEqual(ledger.read_text(), before)
        listed = self.tmp / "l.json"; listed.write_text("an older list")
        self.assertEqual(self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--json", listed).returncode, 0)
        self.assertEqual(len(json.loads(listed.read_text())), 1)
        ledger.unlink()  # nor takes its place before anything is registered
        r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--json", ledger)
        self.assertEqual(r.returncode, 2, r.stderr); self.assertFalse(ledger.exists())

    def test_json_output_never_replaces_any_ledger(self):
        proj, other = self.tmp / "proj", self.tmp / "other"; proj.mkdir(); other.mkdir()
        ledger, theirs = (d / ".ledger" / "ownership.jsonl" for d in (proj, other))
        for d in (proj, other):
            (d / "scratch.txt").write_text("x"); self.propose(d, (d / "scratch.txt", "disposable"))
        hard, soft = self.tmp / "hard", self.tmp / "soft"; os.link(ledger, hard); soft.symlink_to(theirs)
        third = self.tmp / "third" / ".ledger"; third.mkdir(parents=True)
        moved = self.tmp / "moved.jsonl"; moved.write_text("a ledger kept elsewhere"); (third / "ownership.jsonl").symlink_to(moved)
        before = [f.read_text() for f in (ledger, theirs, moved)]
        for out in (f"{hard}/", theirs, soft, third / "ownership.jsonl"):
            with self.subTest(str(out)):
                r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--json", out)
                self.assertEqual(r.returncode, 2, r.stderr); self.assertIn("is the ledger", r.stderr)
                self.assertEqual([f.read_text() for f in (ledger, theirs, moved)], before)
        theirs.write_text("")  # nothing in it to recognise: only the name behind the link says what it is
        r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--json", soft)
        self.assertEqual(r.returncode, 2, r.stderr); self.assertEqual(theirs.read_text(), "")
        ledger.unlink(); hard.unlink()
        r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--json", proj / ".LEDGER" / "ownership.jsonl")
        self.assertEqual(r.returncode, 2, r.stderr); self.assertFalse(ledger.exists())  # the disk may ignore case

    def test_json_output_never_replaces_registrations_under_any_name(self):
        proj, other = self.tmp / "proj", self.tmp / "other"; proj.mkdir(); other.mkdir()
        shared, theirs = self.tmp / "shared", other / ".ledger"; shared.mkdir(); theirs.symlink_to(shared)
        (other / "a").write_text("x"); self.propose(other, (other / "a", "disposable"))
        ledger = shared / "ownership.jsonl"; entry = ledger.read_text()
        link, hard, copy = self.tmp / "link", self.tmp / "hard", self.tmp / "copy"
        link.symlink_to(theirs / "ownership.jsonl"); os.link(ledger, hard)
        for out in (theirs / "ownership.jsonl", ledger, link, hard):
            with self.subTest(out.name):
                r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--json", out)
                self.assertEqual(r.returncode, 2, r.stderr); self.assertEqual(ledger.read_text(), entry)
        for text in (entry[:-20], "\0" * 5000 + entry, "[]" + entry, json.dumps(json.loads(entry), separators=(",", ":"), sort_keys=True), "x" * 5000000 + entry):
            with self.subTest(text[:12]):
                copy.write_text(text)
                r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--json", copy)
                self.assertEqual(r.returncode, 2, r.stderr); self.assertIn("is the ledger", r.stderr); self.assertEqual(copy.read_text(), text)

    def test_json_output_replaces_anything_else(self):
        proj = self.tmp / "proj"; proj.mkdir(); odd = proj / '{"ts": 1, "kind": "disposable"}'; odd.write_text("x"); self.propose(proj, (odd, "disposable"))
        out = self.tmp / "out"
        for before in ("", "[]", None, "notes", "[\n"):  # None: the list of the last time, with that name in it
            with self.subTest(before):
                if before is not None: out.write_text(before)
                for _ in range(2):
                    r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--json", out)
                    self.assertEqual((r.returncode, r.stderr), (0, "")); self.assertEqual([p["path"] for p in json.loads(out.read_text())], [str(odd.resolve())])
        self.assertEqual(self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--json", "/dev/null").returncode, 0)
        r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--json", "/dev/stdout")  # a pipe here
        self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual(len(json.loads(r.stdout)), 1)
        if os.getuid():
            out.chmod(0o200); before = out.stat().st_size
            r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--json", out)
            self.assertEqual(r.returncode, 1, r.stderr); self.assertIn("cannot read", r.stderr); self.assertNotIn("Traceback", r.stderr); self.assertEqual(out.stat().st_size, before)

    def test_path_registered_twice_is_proposed_once(self):
        proj = self.tmp / "proj"; proj.mkdir()
        old = proj / "scratch.txt"; old.write_text("x")
        for _ in range(2):
            self.run_cmd(BIN / "ownership-sweep", "register", proj, old, "--owner", "w", "--kind", "disposable")
        out = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0")
        self.assertEqual(len(json.loads(out.stdout)), 1)
        lst = self.tmp / "l.json"; lst.write_text(out.stdout)
        r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--apply", "--only-list", lst)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("applied 1 of 1", r.stdout)
        self.assertFalse(old.exists())

    def test_apply_failure_is_reported_not_raised(self):
        proj = self.tmp / "proj"; proj.mkdir()
        old = proj / "scratch.txt"; old.write_text("x")
        self.run_cmd(BIN / "ownership-sweep", "register", proj, old, "--owner", "w", "--kind", "disposable")
        out = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0")
        lst = self.tmp / "l.json"; lst.write_text(out.stdout)
        blocker = self.tmp / "blocker"; blocker.write_text("not a dir")
        self.env["SAFE_TRASH_DIR"] = str(blocker / "files")  # safe-trash cannot create its destination
        r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--apply", "--only-list", lst)
        self.assertNotEqual(r.returncode, 0); self.assertNotIn("Traceback", r.stderr)
        self.assertIn("applied 0 of 1", r.stdout); self.assertTrue(old.exists())

    def test_a_project_that_is_not_a_folder_is_an_error(self):
        file = self.tmp / "file"; file.write_text("x")
        for project in (self.tmp / "misspelt", file):
            r = self.run_cmd(BIN / "ownership-sweep", "sweep", project)
            self.assertEqual((r.returncode, r.stdout, r.stderr), (1, "", f"ownership-sweep: {project} is not a folder\n"))
        for project in (file, str(file) + "/", file / "sub"):
            r = self.run_cmd(BIN / "ownership-sweep", "register", project, file / "sub" / "x", "--owner", "w1", "--kind", "disposable")
            self.assertEqual((r.returncode, r.stdout), (1, ""), r.stderr)
            self.assertRegex(r.stderr, r"^ownership-sweep: cannot use .* as a project: (Not a directory|File exists)\n$")
        self.assertEqual(sorted(self.tmp.iterdir()), [file])

    def test_a_ledger_that_cannot_be_used_is_an_error(self):
        one, two, three, four = (self.tmp / n for n in ("one", "two", "three", "four"))
        one.mkdir(); (one / ".ledger").write_text("x"); (two / ".ledger" / "ownership.jsonl").mkdir(parents=True)
        three.mkdir(); (three / ".ledger").symlink_to("gone"); (four / ".ledger").mkdir(parents=True)
        (four / ".ledger" / "ownership.jsonl").write_bytes(b"\xff\xfe{\n")
        for proj, why in ((one, "Not a directory"), (two, "Is a directory"), (three, "No such file or directory"), (four, "it is not text")):
            r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj)
            self.assertEqual((r.returncode, r.stdout, r.stderr), (1, "", f"ownership-sweep: cannot read {proj}/.ledger/ownership.jsonl: {why}\n"))
        five = self.tmp / "five"; (five / ".ledger").mkdir(parents=True); ledger = five / ".ledger" / "ownership.jsonl"
        for target, code, out in (("gone/ownership.jsonl", 1, ""), ("gone/../not-yet.jsonl", 1, ""), ("not-yet.jsonl", 0, "[]\n")):  # register can create only the last
            ledger.unlink(missing_ok=True); ledger.symlink_to(target)
            r = self.run_cmd(BIN / "ownership-sweep", "sweep", five)
            self.assertEqual((r.returncode, r.stdout), (code, out), target)
        six = self.tmp / "six"; (six / "real").mkdir(parents=True); (six / ".ledger").symlink_to("gone/../real")
        r = self.run_cmd(BIN / "ownership-sweep", "sweep", six); self.assertEqual((r.returncode, r.stdout), (1, ""))
        r = self.run_cmd(BIN / "ownership-sweep", "register", two, two / "a", "--owner", "w1", "--kind", "deliverable")
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn(f"ownership-sweep: cannot write {two}/.ledger/ownership.jsonl: Is a directory\n", r.stderr); self.assertNotIn("Traceback", r.stderr)

    def test_json_output_that_cannot_be_written_is_said(self):
        out = self.tmp / "missing" / "list.json"
        r = self.run_cmd(BIN / "ownership-sweep", "sweep", self.tmp, "--json", out)
        self.assertEqual((r.returncode, r.stderr), (1, f"--json: cannot write {out}: No such file or directory\n"))

    def test_register_outside_project_refused(self):
        proj = self.tmp / "proj"; proj.mkdir()
        inside = proj / "a.txt"; inside.write_text("x")
        outside = self.tmp / "outside.txt"; outside.write_text("x")
        self.run_cmd(BIN / "ownership-sweep", "register", proj, inside, "--owner", "w", "--kind", "disposable")
        before = (proj / ".ledger" / "ownership.jsonl").read_text()
        r = self.run_cmd(BIN / "ownership-sweep", "register", proj, outside, "--owner", "w", "--kind", "disposable")
        self.assertEqual(r.returncode, 2); self.assertIn("outside", r.stderr)
        self.assertEqual((proj / ".ledger" / "ownership.jsonl").read_text(), before)

    def test_register_missing_path_warns(self):
        proj = self.tmp / "proj"; proj.mkdir()
        r = self.run_cmd(BIN / "ownership-sweep", "register", proj, proj / "later.txt", "--owner", "w", "--kind", "disposable")
        self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("warning", r.stderr)
        self.assertEqual(len((proj / ".ledger" / "ownership.jsonl").read_text().splitlines()), 1)

    def test_a_path_that_does_not_exist_as_written_takes_nothing(self):
        proj = self.tmp / "proj"; proj.mkdir(); (proj / "x").write_text("somebody else's"); (proj / "file").write_text("x"); (proj / "dir").mkdir()
        for written in ("missing/../x", "file/../x"):
            with self.subTest(written):
                r = self.run_cmd(BIN / "ownership-sweep", "register", proj, f"{proj}/{written}", "--owner", "w", "--kind", "disposable")
                self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("does not exist yet", r.stderr); self.assertIn("will be kept until you register it again", r.stderr)
                r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0"); self.assertEqual(json.loads(r.stdout), []); self.assertIn("kept", r.stderr)
        self.assertEqual(len(self.propose(proj, (f"{proj}/dir/../x", "disposable"))), 1)

    def test_a_path_that_does_not_exist_as_written_keeps_its_folder(self):
        proj = self.tmp / "proj"; (proj / "out").mkdir(parents=True); keep = proj / "out" / "keep.txt"; keep.write_text("x"); lst = self.tmp / "l.json"
        for written in ("missing/../out/keep.txt", "out/keep.txt/"):
            with self.subTest(written):
                rows = self.propose(proj, (proj / "out", "disposable"), (f"{proj}/{written}", "disposable"))
                lst.write_text(json.dumps([x for x in rows if not x["path"].endswith("keep.txt")]))  # the reviewer only wants the folder to go
                r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--apply", "--only-list", lst)
                self.assertTrue(keep.exists(), r.stdout); self.assertIn("does not exist as written", r.stderr)
        self.assertEqual(len(self.propose(proj, (keep, "disposable"))), 2)  # registered by its own path, both can go again
        one, two = proj / "one", proj / "two"; one.write_text("x"); os.link(one, two)  # the same file by another path
        self.assertNotIn(str(one.resolve()), [r["path"] for r in self.propose(proj, (one, "disposable"), (f"{two}/", "disposable"))])

    def test_negative_or_nan_days_is_rejected(self):
        proj = self.tmp / "proj"; proj.mkdir()
        f = proj / "fresh.txt"; f.write_text("x")
        self.run_cmd(BIN / "ownership-sweep", "register", proj, f, "--owner", "w", "--kind", "disposable")
        for days in ("-1", "nan"):
            r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", days)
            self.assertEqual(r.returncode, 2, days + r.stdout)
            self.assertIn("--days", r.stderr)

    def test_without_days_the_limit_is_seven_days(self):
        proj = self.tmp / "proj"; proj.mkdir(); led = proj / ".ledger" / "ownership.jsonl"
        week = 7 * 86400
        for age, proposed in ((week + 3, ["s.txt"]), (week - 60, [])):
            with self.subTest(age=age):
                (proj / "s.txt").write_text("x"); led.exists() and led.write_text("")
                self.run_cmd(BIN / "ownership-sweep", "register", proj, proj / "s.txt", "--owner", "w", "--kind", "disposable")
                led.write_text(json.dumps(dict(json.loads(led.read_text()), ts=time.time() - age)) + "\n")
                r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj)
                self.assertEqual((r.returncode, [Path(p["path"]).name for p in json.loads(r.stdout)]), (0, proposed), r.stderr)

    def test_of_two_registrations_at_the_same_time_the_last_line_wins(self):
        proj = self.tmp / "proj"; proj.mkdir(); (proj / "s.txt").write_text("x"); led = proj / ".ledger" / "ownership.jsonl"
        self.propose(proj, (proj / "s.txt", "disposable"))
        first = json.loads(led.read_text())
        for kinds, proposed in ((("disposable", "deliverable"), 0), (("deliverable", "disposable"), 1)):
            with self.subTest(kinds):
                led.write_text("".join(json.dumps(dict(first, kind=k)) + "\n" for k in kinds))
                r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0")
                self.assertEqual(len(json.loads(r.stdout)), proposed, r.stderr)

    def test_record_with_one_field_missing_or_of_the_wrong_kind_is_skipped(self):
        proj = self.tmp / "proj"; proj.mkdir(); (proj / "s.txt").write_text("x"); led = proj / ".ledger" / "ownership.jsonl"
        self.propose(proj, (proj / "s.txt", "disposable"))
        good = json.loads(led.read_text())
        without = lambda key: {k: v for k, v in good.items() if k != key}
        for bad in (without("path"), without("kind"), without("ts"), dict(good, path=5), dict(good, ts="1"), [], [good], "text", 5, None):
            with self.subTest(bad):
                led.write_text(json.dumps(bad) + "\n")
                r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0")
                self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "[]\n", "skipping a damaged record on ledger line 1: missing path, kind or ts\n"))

    def test_the_note_is_kept(self):
        proj = self.tmp / "proj"; proj.mkdir(); (proj / "s.txt").write_text("x"); led = proj / ".ledger" / "ownership.jsonl"
        for extra, note in ((("--note", "from the build"), "from the build"), ((), "")):
            self.run_cmd(BIN / "ownership-sweep", "register", proj, proj / "s.txt", "--owner", "w", "--kind", "disposable", *extra)
            self.assertEqual(json.loads(led.read_text().splitlines()[-1])["note"], note)

    def test_sourcing_the_example_config_exports_the_variables(self):
        cfg = BIN.parent / "examples" / "config.example.env"
        r = subprocess.run(["bash", "-c", '. "$1" && env', "bash", str(cfg)], env={"HOME": str(self.tmp), "PATH": os.environ["PATH"]}, capture_output=True, text=True)
        self.assertIn(f"SAFE_TRASH_DIR={self.tmp}/.local/share/Trash/files", r.stdout)
        self.assertIn(f"SAFE_TRASH_LOG={self.tmp}/.local/share/Trash/safe-trash.log", r.stdout)

    def propose(self, proj, *entries):
        for path, kind in entries:
            r = self.run_cmd(BIN / "ownership-sweep", "register", proj, path, "--owner", "w", "--kind", kind)
            self.assertEqual(r.returncode, 0, r.stderr)
        r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0")
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_only_what_was_there_when_registered_is_taken(self):
        def sub(name, change, legacy=False):
            with self.subTest(name):
                proj = self.tmp / name.replace(" ", "-"); d = proj / "tmp"; (d / "sub").mkdir(parents=True)
                (d / "a.log").write_text("x"); (proj / "f.txt").write_text("x")
                rows = self.propose(proj, (d, "disposable"), (proj / "f.txt", "disposable"))
                self.assertEqual(len(rows), 2)
                if legacy:
                    led = proj / ".ledger" / "ownership.jsonl"
                    led.write_text("".join(json.dumps({k: v for k, v in json.loads(x).items() if k != "contents"}) + "\n" for x in led.read_text().splitlines()))
                keep = change(proj, d)
                before = keep.read_text()
                # the list was reviewed before the change
                lst = self.tmp / "l.json"; lst.write_text(json.dumps(rows))
                out = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0")
                r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--apply", "--only-list", lst)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertTrue(keep.exists(), "taken: " + keep.name); self.assertEqual(keep.read_text(), before)
                gone = {str(keep), str(keep.parent), str(d)} if d in keep.parents else {str(keep)}
                self.assertFalse(gone & {x["path"].replace(str(self.tmp.resolve()), str(self.tmp)) for x in json.loads(out.stdout)})
                self.assertIn("kept", out.stderr); self.assertIn("kept", r.stderr)
        def write(p, text="mine"):
            p.write_text(text); return p
        def reuse_file(proj, d):
            (proj / "f.txt").rename(self.tmp / "gone.txt"); return write(proj / "f.txt")
        def reuse_folder(proj, d):  # same names, and older than the registration
            other = proj / "photos"; (other / "sub").mkdir(parents=True); write(other / "a.log"); os.utime(other / "a.log", (1, 1))
            d.rename(proj / "gone"); other.rename(d); return d / "a.log"
        def move_folder_in(proj, d):
            other = proj / "photos"; other.mkdir(); write(other / "p.jpg"); os.utime(other / "p.jpg", (1, 1))
            other.rename(d / "sub" / "photos"); return d / "sub" / "photos" / "p.jpg"
        sub("file added to the folder", lambda proj, d: write(d / "human2.txt"))
        sub("folder moved into the folder", move_folder_in)
        sub("file edited in the folder", lambda proj, d: write(d / "a.log"))
        sub("registered file edited", lambda proj, d: write(proj / "f.txt"))
        sub("name used again by another file", reuse_file)
        sub("name used again by another folder", reuse_folder)
        sub("folder registered by an earlier version", lambda proj, d: d / "a.log", legacy=True)

    def test_path_that_changes_while_another_is_being_moved_is_kept(self):
        def sub(name, change):
            with self.subTest(name):
                proj = self.tmp / name.replace(" ", "-"); one, two = proj / "one", proj / "two"
                for d in (one, two): d.mkdir(parents=True); (d / "a.log").write_text("x")
                rows = self.propose(proj, (one, "disposable"), (two, "disposable"))
                self.assertEqual(len(rows), 2)
                lst = self.tmp / "l.json"; lst.write_text(json.dumps(rows))
                # this mv does its work and then, while the first folder is on its way, somebody uses the second
                env = self.fake_tool("mv", f'/bin/mv "$@" || exit 1\n[ -e "{proj}/done" ] && exit 0\n: > "{proj}/done"\n{change(proj, two)}')
                r = subprocess.run([str(BIN / "ownership-sweep"), "sweep", str(proj), "--days", "0", "--apply", "--only-list", str(lst)], env=env, capture_output=True, text=True)
                self.assertFalse(one.exists(), r.stderr)
                self.assertTrue((two / "a.log").exists(), "taken: two")
                self.assertEqual(r.returncode, 1); self.assertIn("kept", r.stderr); self.assertIn("applied 1 of 2", r.stdout)
        sub("file added", lambda proj, two: f'echo mine > "{two}/human.txt"')
        sub("file edited", lambda proj, two: f'echo mine > "{two}/a.log"')
        sub("registered as deliverable", lambda proj, two: f'"{BIN}/ownership-sweep" register "{proj}" "{two}/a.log" --owner w --kind deliverable')

    def test_the_whole_list_is_applied_when_nobody_reads_the_output(self):
        proj = self.tmp / "proj"; proj.mkdir(); files = [proj / n for n in ("a", "b", "c")]
        for f in files:
            f.write_text("x"); self.assertEqual(self.run_cmd(BIN / "ownership-sweep", "register", proj, f, "--owner", "w", "--kind", "disposable").returncode, 0)
        lst = self.tmp / "l.json"; lst.write_text(self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0").stdout)
        self.assertEqual(self.nobody_reads(BIN / "ownership-sweep", "sweep", proj, "--days", "0"), 0)
        lst.write_text(json.dumps(["never registered", *json.loads(lst.read_text())]))
        self.assertEqual(self.nobody_reads(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--apply", "--only-list", lst), 0)
        self.assertEqual([f.name for f in files if f.exists()], [])

    def test_the_exit_code_is_the_same_when_nobody_reads_the_error(self):
        sweep = (BIN / "ownership-sweep", "sweep", self.tmp)
        for args in ((BIN / "ownership-sweep",), (BIN / "ownership-sweep", "--help"), (*sweep, "--apply"), (*sweep, "--apply", "--only-list", self.tmp / "none")):
            with self.subTest(args[1:]): self.assertEqual(self.nobody_reads(*args), self.run_cmd(*args).returncode)

    def test_path_registered_again_after_the_list_was_made_is_kept(self):
        proj = self.tmp / "proj"; sub = proj / "tmp" / "sub"; sub.mkdir(parents=True)
        lst = self.tmp / "l.json"; lst.write_text(json.dumps(self.propose(proj, (proj / "tmp", "disposable"), (sub, "disposable"))))
        (sub / "new.txt").write_text("not in the reviewed list")
        apply = (BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--apply", "--only-list", lst)
        for again in ((sub,), (proj / "tmp",)):  # the folder outside must not take what is kept inside either
            self.propose(proj, *((p, "disposable") for p in again))
            r = self.run_cmd(*apply)
            self.assertTrue((sub / "new.txt").exists(), "taken: new.txt")
            self.assertEqual(r.returncode, 1, r.stderr); self.assertIn("registered again", r.stderr)
        lst.write_text(json.dumps(self.propose(proj)))
        r = self.run_cmd(*apply)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertFalse((proj / "tmp").exists())

    def test_what_is_on_the_list_and_not_applied_is_named(self):
        proj = self.tmp.resolve() / "proj"; proj.mkdir(); led = proj / ".ledger" / "ownership.jsonl"; lst = self.tmp / "l.json"
        def register(name, kind="disposable", days=0):
            self.assertEqual(self.run_cmd(BIN / "ownership-sweep", "register", proj, proj / name, "--owner", "w", "--kind", kind).returncode, 0)
            rows = [json.loads(x) for x in led.read_text().splitlines()]; rows[-1]["ts"] -= days * 86400
            led.write_text("".join(json.dumps(x) + "\n" for x in rows))
        for name in ("again", "changed", "gone", "go", "new", "report", "box/recent", "out/draft"):
            (proj / name).parent.mkdir(exist_ok=True); (proj / name).write_text("x")
        for name in ("again", "changed", "gone", "go", "box", "out/draft"): register(name, days=30)
        self.assertEqual(self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "7", "--json", lst).returncode, 0)
        old = {Path(x["path"]).name: x for x in json.loads(lst.read_text())}; self.assertEqual(len(old), 6)
        for name in ("again", "new", "box/recent"): register(name)
        for name in ("report", "out"): register(name, "deliverable", 30)
        (proj / "changed").write_text("mine"); (proj / "gone").unlink()
        rows = json.loads(led.read_text().splitlines()[-4]); self.assertTrue(rows["path"].endswith("new"))
        def apply(rows, code, *said, applied=0):
            lst.write_text(json.dumps(rows)); before = sorted(proj.rglob("*"))
            r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "7", "--apply", "--only-list", lst)
            self.assertEqual(r.returncode, code, r.stderr); self.assertIn(f"applied {applied} of", r.stdout)
            self.assertEqual(len(before) - len(sorted(proj.rglob("*"))), applied)
            on_list = [x for x in r.stderr.splitlines() if any(f" {p}: " in x for p in (y if isinstance(y, str) else y["path"] for y in rows))]
            self.assertEqual(len(on_list), len(said), r.stderr)
            for line, why in zip(on_list, said): self.assertIn(why, line)
        with self.subTest("registered again, too recent to be proposed"):
            apply([old["again"]], 1, "registered again after the list was made")
        with self.subTest("list made with fewer days"):
            apply([dict(old["again"], path=rows["path"], ts=rows["ts"])], 0, "less than 7 days ago")
        with self.subTest("changed before the check: said once"):
            apply([old["changed"]], 0, "not registered as they are now")
        with self.subTest("the others"):
            apply([str(proj / "nothing"), "bad\0/path", old["gone"], str(proj / "report"), old["box"], old["draft"]], 0, "not registered in this project",
                  "not registered in this project", "not there", "registered as deliverable", "something that has to stay", "inside a deliverable folder")
        with self.subTest("items without a path"):
            lst.write_text(json.dumps([{"Path": "/x"}, ["/x"], 5, None]))
            r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--apply", "--only-list", lst)
            self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual(r.stderr.count("has no path: "), 4)
        with self.subTest("another spelling of a proposal"):
            apply([f"{proj}//go"], 0, f"as {proj}/go")
        with self.subTest("both spellings"):
            apply([f"{proj}//go", f"{proj}/go"], 0, applied=1)

    def test_a_list_made_by_an_earlier_version_is_kept_for_the_right_reason(self):
        proj = self.tmp / "proj"; proj.mkdir(); (proj / "a").write_text("x"); lst = self.tmp / "l.json"
        lst.write_text(json.dumps([{k: v for k, v in x.items() if k != "ts"} for x in self.propose(proj, (proj / "a", "disposable"))]))
        r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--apply", "--only-list", lst)
        self.assertEqual(r.returncode, 1, r.stderr); self.assertTrue((proj / "a").exists())
        self.assertNotIn("registered again", r.stderr); self.assertIn("does not say when it was registered", r.stderr)
        led = proj / ".ledger" / "ownership.jsonl"; e = json.loads(led.read_text())
        old = {k: v for k, v in dict(e, ts=e["ts"] - 30 * 86400).items() if k != "contents"}
        for name, rows in (("ledger of that version too", [old]), ("registered again today", [old, e])):
            with self.subTest(name):
                led.write_text("".join(json.dumps(x) + "\n" for x in rows))
                r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "7", "--apply", "--only-list", lst)
                self.assertEqual(r.returncode, 1, r.stderr); self.assertTrue((proj / "a").exists())
                self.assertIn("does not say when it was registered", r.stderr); self.assertNotIn("--days", r.stderr)

    def test_without_a_current_folder_absolute_paths_still_work(self):
        proj = self.tmp.resolve() / "proj"; proj.mkdir(); (proj / "a").write_text("x"); lst = self.tmp.resolve() / "l.json"; led = proj / ".ledger" / "ownership.jsonl"
        def run(*args):
            work = self.tmp / "work"; work.mkdir()
            return self.run_cmd("sh", "-c", 'cd "$1" && rmdir "$1" && shift && exec "$@"', "sh", work.resolve(), BIN / "ownership-sweep", *args)
        new = ("--owner", "w", "--kind", "disposable")
        for args in (("register", proj, "a", *new), ("register", "proj", proj / "a", *new), ("sweep", "proj"), ("sweep", proj, "--json", "l.json")):
            with self.subTest(args):
                r = run(*args); self.assertNotEqual(r.returncode, 0); self.assertNotIn("Traceback", r.stderr); self.assertIn("use absolute paths", r.stderr)
                self.assertFalse(led.exists())
        r = run("register", proj, proj / "a", *new); self.assertEqual(r.returncode, 0, r.stderr)
        r = run("sweep", proj, "--days", "0", "--json", lst); self.assertEqual(r.returncode, 0, r.stderr)
        r = run("sweep", proj, "--days", "0", "--apply", "--only-list", lst); self.assertEqual(r.returncode, 0, r.stderr); self.assertFalse((proj / "a").exists())

    def test_folder_that_cannot_be_read_whole_is_kept(self):
        proj = self.tmp / "proj"; priv = proj / "tmp" / "priv"; priv.mkdir(parents=True); (priv / "n").write_text("x")
        self.assertEqual(len(self.propose(proj, (proj / "tmp", "disposable"))), 1)
        priv.chmod(0)
        try:
            if os.access(priv, os.R_OK):
                self.skipTest("running as root")
            r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0")
        finally:
            priv.chmod(0o755)
        self.assertEqual(json.loads(r.stdout), []); self.assertIn("kept", r.stderr)

    def test_registering_again_accepts_what_is_inside_now(self):
        proj = self.tmp / "proj"; (proj / "tmp").mkdir(parents=True)
        self.propose(proj, (proj / "tmp", "disposable"))
        (proj / "tmp" / "out.log").write_text("x")
        self.assertEqual(len(self.propose(proj, (proj / "tmp", "disposable"))), 1)

    def test_folder_holding_a_deliverable_is_not_proposed(self):
        proj = self.tmp / "proj"; (proj / "out").mkdir(parents=True); (proj / "out" / "report.txt").write_text("x")
        self.assertEqual(self.propose(proj, (proj / "out", "disposable"), (proj / "out" / "report.txt", "deliverable")), [])

    def test_old_folder_holding_a_recent_disposable_is_kept(self):
        proj = self.tmp / "proj"; new = proj / "tmp" / "sub" / "today.txt"; new.parent.mkdir(parents=True); new.write_text("x")
        (proj / "tmp" / "old.txt").write_text("x")
        (proj / "link").symlink_to("tmp/sub")
        led = proj / ".ledger" / "ownership.jsonl"
        def sweep(child, days, *extra):
            rows = [(proj / "tmp", 30), (proj / "tmp" / "old.txt", 30), (proj / "link", 30), (child, days)]
            if led.exists(): led.write_text("")
            for p, _ in rows: self.run_cmd(BIN / "ownership-sweep", "register", proj, p, "--owner", "w", "--kind", "disposable")
            aged = [dict(json.loads(line), ts=time.time() - d * 86400) for line, (_, d) in zip(led.read_text().splitlines(), rows)]
            led.write_text("".join(json.dumps(e) + "\n" for e in aged))
            r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "7", *extra)
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout
        names = lambda out: sorted(Path(p["path"]).name for p in json.loads(out))
        old = sweep(new, 30)
        self.assertEqual(names(old), ["link", "old.txt", "tmp", "today.txt"])  # everything is old
        self.assertEqual(names(sweep(new, 0)), ["link", "old.txt"])
        self.assertEqual(names(sweep(proj / "link" / "today.txt", 0)), ["old.txt"])  # reached through the link
        priv = proj / "tmp" / "priv"; priv.mkdir(); (priv / "n").write_text("x"); priv.chmod(0)
        try:
            with self.subTest("recent file in a folder that cannot be opened"):
                self.assertEqual(names(sweep(priv / "n", 0)), ["link", "old.txt"])
        finally:
            priv.chmod(0o755)
        with self.subTest("registered today, not created yet"):
            self.assertEqual(names(sweep(proj / "tmp" / "later.txt", 0)), ["link", "old.txt"])
        # a list reviewed before the recent file was registered must not take it either
        lst = self.tmp / "l.json"; lst.write_text(json.dumps([x["path"] for x in json.loads(old)]))
        sweep(new, 0, "--apply", "--only-list", lst)
        self.assertTrue(new.exists()); self.assertFalse((proj / "tmp" / "old.txt").exists())

    def test_folder_is_kept_when_something_inside_was_left_out_of_the_list(self):
        proj = self.tmp / "proj"; (proj / "tmp").mkdir(parents=True)
        keep = proj / "tmp" / "keep.txt"; keep.write_text("x"); go = proj / "tmp" / "go.txt"; go.write_text("x")
        rows = self.propose(proj, *((p, "disposable") for p in (proj / "tmp", keep, go)))
        lst = self.tmp / "l.json"
        def apply(items):
            lst.write_text(json.dumps(items))
            r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--apply", "--only-list", lst)
            self.assertEqual(r.returncode, 0, r.stderr)
        apply([x for x in rows if not x["path"].endswith("keep.txt")])
        self.assertTrue(keep.exists()); self.assertFalse(go.exists())
        apply(rows)
        self.assertFalse((proj / "tmp").exists())

    def test_what_was_left_out_keeps_its_folder_in_any_spelling(self):
        tried = 0
        for n, (folder, other) in enumerate((("out", "Out"), ("caf\u00e9", "cafe\u0301"))):
            proj = self.tmp / f"spelling{n}"; keep = proj / folder / "keep.txt"; keep.parent.mkdir(parents=True); keep.write_text("x"); go = proj / "go.txt"; go.write_text("x")
            if not (proj / other).exists(): continue  # this disk keeps both spellings apart
            tried += 1
            with self.subTest(folder):
                rows = self.propose(proj, (proj / other, "disposable"), (keep, "disposable"), (go, "disposable")); self.assertEqual(len(rows), 3)
                lst = self.tmp / "l.json"
                for listed, kept in (([x for x in rows if not x["path"].endswith("keep.txt")], True), (rows, False)):
                    lst.write_text(json.dumps(listed))
                    self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--apply", "--only-list", lst)
                    self.assertEqual(keep.exists(), kept); self.assertFalse(go.exists())
        if not tried: self.skipTest("file system keeps both spellings apart")

    def apply_while_waiting(self, proj, rows, change, env=None):
        """Apply a list that arrives through a named pipe: change() runs after the proposals are made and before the list is read."""
        pipe = self.tmp / f"{proj.name}.pipe"; os.mkfifo(pipe)
        p = subprocess.Popen([str(BIN / "ownership-sweep"), "sweep", str(proj), "--days", "0", "--apply", "--only-list", str(pipe)], env=env or self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        end = time.time() + 30
        while True:
            try:
                fd = os.open(pipe, os.O_WRONLY | os.O_NONBLOCK); break  # it only opens when somebody is reading
            except OSError:
                if time.time() > end or p.poll() is not None: p.kill(); self.fail("nobody read the list: " + p.communicate()[1])
                time.sleep(0.01)
        change()
        with os.fdopen(fd, "w") as fh: fh.write(json.dumps(rows))
        out, err = p.communicate(timeout=30)
        return p.returncode, out, err

    def test_a_path_that_disappears_does_not_stop_the_others(self):
        proj = self.tmp / "proj"; proj.mkdir(); gone, go = proj / "gone.txt", proj / "go.txt"; gone.write_text("x"); go.write_text("x")
        rows = self.propose(proj, (gone, "disposable"), (go, "disposable"))
        code, out, err = self.apply_while_waiting(proj, rows, lambda: gone.rename(self.tmp / "aside"))
        self.assertNotIn("Traceback", err); self.assertFalse(go.exists()); self.assertIn("applied 1 of 2", out)
        self.assertEqual(code, 1); self.assertIn("gone.txt: cannot read all of it", err)

    def test_a_folder_that_comes_back_still_keeps_what_was_left_out(self):
        proj = self.tmp / "proj"; out, keep, go = proj / "out", proj / "out" / "keep.txt", proj / "a" / "b" / "go.txt"
        for f in (keep, go): f.parent.mkdir(parents=True); f.write_text("x")
        rows = self.propose(proj, (out, "disposable"), (keep, "disposable"), (go, "disposable")); self.assertEqual(len(rows), 3)
        env = self.fake_tool("mv", f'[ ! -e "{self.tmp}/aside" ] || /bin/mv "{self.tmp}/aside" "{out}"\n/bin/mv "$@"')  # it is back before its turn
        _, said, err = self.apply_while_waiting(proj, [x for x in rows if x["path"] != os.path.realpath(keep)], lambda: out.rename(self.tmp / "aside"), env)
        self.assertNotIn("Traceback", err); self.assertTrue(keep.exists(), err); self.assertFalse(go.exists()); self.assertIn("applied 1 of 3", said)

    def test_what_is_kept_for_something_left_out_is_named(self):
        proj = self.tmp.resolve() / "proj"; keep = proj / "out" / "keep.txt"; keep.parent.mkdir(parents=True); keep.write_text("x")
        one, two, go = proj / "one", proj / "two", proj / "go.txt"; one.write_text("x"); os.link(one, two); go.write_text("x")
        rows = self.propose(proj, *((p, "disposable") for p in (keep.parent, keep, one, two, go)))
        lst = self.tmp / "l.json"; lst.write_text(json.dumps([x for x in rows if x["path"] not in (str(keep), str(two))]))
        r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--apply", "--only-list", lst)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("applied 1 of 5", r.stdout); self.assertFalse(go.exists()); self.assertTrue(keep.exists() and one.exists())
        self.assertEqual(sorted(r.stderr.splitlines()), [f"kept {one}: the same item was left out of the list under another path", f"kept {keep.parent}: something in it was left out of the list"])

    def test_disposable_inside_a_deliverable_folder_is_not_proposed(self):
        proj = self.tmp / "proj"; (proj / "out" / "sub").mkdir(parents=True); (proj / "out" / "sub" / "draft.txt").write_text("x")
        self.assertEqual(self.propose(proj, (proj / "out", "deliverable"), (proj / "out" / "sub" / "draft.txt", "disposable")), [])

    def test_dot_dot_after_a_link_means_what_the_system_means(self):
        proj = self.tmp.resolve() / "proj"; (proj / "deep" / "dir").mkdir(parents=True); (proj / "link").symlink_to("deep/dir"); (proj / "a").mkdir()
        (proj / "x").write_text("somebody else's"); (proj / "deep" / "x").write_text("the worker's"); (proj / "b").mkdir()
        rows = self.propose(proj, (f"{proj}/link/../x", "disposable"), (f"{proj}/a/../b/", "disposable"))
        self.assertEqual([r["path"] for r in rows], [str(proj / "deep" / "x"), str(proj / "b")])
        r = self.run_cmd(BIN / "safe-trash", f"{proj}/link/../x"); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((proj / "x").exists()); self.assertFalse((proj / "deep" / "x").exists())
        (self.tmp / "else" / "dir").mkdir(parents=True); (self.tmp / "else" / "x").write_text("x"); (proj / "out").symlink_to(self.tmp.resolve() / "else" / "dir")
        r = self.run_cmd(BIN / "ownership-sweep", "register", proj, f"{proj}/out/../x", "--owner", "w", "--kind", "disposable")
        self.assertEqual(r.returncode, 2, r.stdout); self.assertIn("outside", r.stderr)

    def test_disposable_inside_a_folder_a_deliverable_links_to_is_not_proposed(self):
        proj = self.tmp / "proj"; (proj / "dist").mkdir(parents=True); (proj / "build").mkdir(); (proj / "build" / "app.bin").write_text("x")
        (proj / "dist" / "link").symlink_to("../build")
        self.assertEqual(self.propose(proj, (proj / "dist", "deliverable"), (proj / "build" / "app.bin", "disposable")), [])

    def test_deliverable_registered_with_other_case_is_kept(self):
        proj = self.tmp / "proj"; (proj / "out" / "a" / "b").mkdir(parents=True)
        (proj / "out" / "a" / "b" / ".Informe").write_text("x")
        if not (proj / "OUT").exists():
            self.skipTest("case-sensitive file system")
        self.assertEqual(self.propose(proj, (proj / "Out", "disposable"), (proj / "out" / "a" / "b" / ".Informe", "deliverable")), [])

    def test_deliverable_symlink_into_disposable_folder_is_kept_through_symlinks(self):
        proj = self.tmp / "proj"; (proj / "out").mkdir(parents=True); (proj / "mid").mkdir()
        (proj / "out" / "report.txt").write_text("x")
        (proj / "mid" / "hop").symlink_to("../out/report.txt")
        (proj / "final.txt").symlink_to("mid/hop")
        got = self.propose(proj, (proj / "out", "disposable"), (proj / "mid", "disposable"), (proj / "final.txt", "deliverable"))
        self.assertEqual(got, [])

    def test_folder_link_chain_is_kept_through_symlinks(self):
        proj = self.tmp / "proj"; (proj / "real").mkdir(parents=True); (proj / "hops").mkdir()
        (proj / "real" / "report.txt").write_text("x")
        (proj / "hops" / "second").symlink_to("../real")
        (proj / "first").symlink_to("hops/second")
        got = self.propose(proj, (proj / "hops", "disposable"), (proj / "first", "disposable"),
                           (proj / "first" / "report.txt", "deliverable"))
        self.assertEqual(got, [])

    def test_a_long_chain_of_symlinks_is_followed_to_its_end(self):
        """40 links in a row, as many as Linux follows. The folder with the real file has to stay."""
        proj = self.tmp / "proj"; (proj / "real").mkdir(parents=True); (proj / "hops").mkdir(); (proj / "real" / "report.txt").write_text("x")
        for i in range(1, 40): (proj / "hops" / str(i)).symlink_to(str(i - 1) if i > 1 else "../real/report.txt")
        (proj / "final").symlink_to("hops/39")
        self.assertEqual(self.propose(proj, (proj / "real", "disposable"), (proj / "final", "deliverable")), [])

    def test_symlinks_that_lead_to_each_other_do_not_hang_it(self):
        proj = self.tmp / "proj"; proj.mkdir(); (proj / "a").symlink_to("b"); (proj / "b").symlink_to("a"); (proj / "old").write_text("x")
        for p, kind in (("a", "deliverable"), ("old", "disposable")):
            subprocess.run([str(BIN / "ownership-sweep"), "register", str(proj), str(proj / p), "--owner", "w", "--kind", kind], env=self.env, check=True, capture_output=True)
        r = subprocess.run([str(BIN / "ownership-sweep"), "sweep", str(proj), "--days", "0"], env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual((r.returncode, [Path(p["path"]).name for p in json.loads(r.stdout)]), (0, ["old"]), r.stderr)

    def test_link_inside_a_deliverable_folder_is_kept_through_symlinks(self):
        proj = self.tmp / "proj"; (proj / "build").mkdir(parents=True); (proj / "dist").mkdir()
        (proj / "build" / "app.bin").write_text("x")
        (proj / "dist" / "app.bin").symlink_to("../build/app.bin")
        got = self.propose(proj, (proj / "build", "disposable"), (proj / "dist", "deliverable"))
        self.assertEqual(got, [])

    def test_folders_reached_through_a_linked_folder_are_kept_through_symlinks(self):
        proj = self.tmp / "proj"; (proj / "dist").mkdir(parents=True); (proj / "build").mkdir(); (proj / "other").mkdir()
        (proj / "other" / "x").write_text("x")
        (proj / "dist" / "link").symlink_to("../build")
        (proj / "build" / "x").symlink_to("../other/x")
        (proj / "build" / "loop").symlink_to("../dist")
        got = self.propose(proj, (proj / "other", "disposable"), (proj / "dist", "deliverable"))
        self.assertEqual(got, [])

    def test_apply_folder_registered_before_its_file(self):
        proj = self.tmp / "proj"; (proj / "tmp").mkdir(parents=True); (proj / "tmp" / "a.log").write_text("x")
        lst = self.tmp / "l.json"
        lst.write_text(json.dumps(self.propose(proj, (proj / "tmp", "disposable"), (proj / "tmp" / "a.log", "disposable"))))
        r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--apply", "--only-list", lst)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertFalse((proj / "tmp").exists())
        self.assertEqual(len(list((self.tmp / "trash" / "files").iterdir())), 2)

    def test_apply_order_ignores_unicode_spelling_length(self):
        proj = self.tmp / "proj"; proj.mkdir()
        long_form, short_form = proj / ("e\u0301" * 5), proj / ("\u00e9" * 5)
        long_form.mkdir(); (long_form / "a").write_text("x")
        if not short_form.exists():
            self.skipTest("file system keeps Unicode forms apart")
        lst = self.tmp / "l.json"
        lst.write_text(json.dumps(self.propose(proj, (long_form, "disposable"), (short_form / "a", "disposable"))))
        r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--apply", "--only-list", lst)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertFalse(long_form.exists())

    def test_file_inside_a_folder_named_dash(self):
        work = self.tmp / "work"; (work / "-").mkdir(parents=True); (work / "-" / "a.txt").write_text("x")
        old = self.tmp / "old"; old.mkdir(); (old / "a.txt").write_text("keep")
        r = subprocess.run([str(BIN / "safe-trash"), "--", "-/a.txt"], cwd=work, env=dict(self.env, OLDPWD=str(old)), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertFalse((work / "-" / "a.txt").exists())
        self.assertEqual((old / "a.txt").read_text(), "keep")

    def test_very_long_name_is_trashed(self):
        # two-byte letters at both offsets: one of them has a character across the cut
        for i, name in enumerate(("a" * 250, "\u00e9" * 120, "a" + "\u00e9" * 120)):
            f = self.tmp / name; f.write_text("x")
            self.env["SAFE_TRASH_DIR"] = str(self.tmp / str(i) / "files")
            r = subprocess.run([str(BIN / "safe-trash"), str(f)], env=dict(self.env, LC_ALL="C"), capture_output=True)
            self.assertEqual(r.returncode, 0, r.stderr); self.assertFalse(f.exists())
            moved = os.listdir(os.fsencode(self.env["SAFE_TRASH_DIR"]))
            self.assertEqual(len(moved), 1); moved[0].decode("utf-8")

    def test_long_name_without_iconv_keeps_a_unique_name(self):
        env = self.fake_tool("iconv", "exit 1")
        f = self.tmp / ("a" * 250); f.write_text("new")
        trash = self.tmp / "trash" / "files"; trash.mkdir(parents=True); (trash / f.name).write_text("old")
        r = subprocess.run([str(BIN / "safe-trash"), str(f)], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertFalse(f.exists())
        self.assertEqual(sorted(p.read_text() for p in trash.iterdir()), ["new", "old"])

    def test_occupied_destination_is_not_reported_as_trashed(self):
        env = self.fake_tool("date", "echo 20260101-000000")
        trash = self.tmp / "trash" / "files"; trash.mkdir(parents=True)
        for make in ('echo old > "$t"', 'mkdir "$t"', 'ln -s nowhere "$t"'):
            f = self.tmp / "a.txt"; f.write_text("new")
            # exec keeps the PID, so the name safe-trash is going to pick is known in advance
            script = 't="$2/20260101-000000-$$-1-a.txt"; ' + make + '; exec "$1" "$3"'
            r = subprocess.run(["bash", "-c", script, "_", str(BIN / "safe-trash"), str(trash), str(f)], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stdout); self.assertEqual(f.read_text(), "new")

    def test_home_in_other_case_refused(self):
        home = self.tmp / "home"; home.mkdir()
        if not (self.tmp / "HOME").exists():
            self.skipTest("case-sensitive file system")
        r = subprocess.run([str(BIN / "safe-trash"), str(self.tmp / "HOME")], env=dict(self.env, HOME=str(home)), capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout); self.assertTrue(home.exists())

    def test_registered_folder_that_holds_home_is_kept(self):
        proj = self.tmp / "proj"; home = proj / "box" / "me"; home.mkdir(parents=True); self.env["HOME"] = str(home)
        listed = self.tmp / "list.json"
        self.assertEqual(self.run_cmd(BIN / "ownership-sweep", "register", proj, proj / "box", "--owner", "w", "--kind", "disposable").returncode, 0)
        self.assertEqual(self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--json", listed).returncode, 0)
        r = self.run_cmd(BIN / "ownership-sweep", "sweep", proj, "--days", "0", "--apply", "--only-list", listed)
        self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("refusing", r.stderr); self.assertIn("applied 0 of 1", r.stdout); self.assertTrue(home.is_dir())

    def test_help_does_not_need_the_docstring(self):  # uv puts its own lines before the program when it installs it
        r = self.run_cmd(sys.executable, "-OO", BIN / "ownership-sweep", "--help")
        self.assertIn("ownership-sweep register <project_dir>", r.stdout, r.stderr)

    def test_apply_requires_list(self):
        self.assertNotEqual(self.run_cmd(BIN / "ownership-sweep", "sweep", self.tmp, "--apply").returncode, 0)

if __name__ == "__main__":
    unittest.main()
