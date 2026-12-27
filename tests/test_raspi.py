"""stick/raspi.py on a small image that looks like the one of Ubuntu for the Raspberry Pi."""
import json
import lzma
import os
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

STICK = Path(__file__).resolve().parents[1] / "stick"
sys.path.insert(0, str(STICK))
with mock.patch.object(sys, "dont_write_bytecode", True):  # build.sh would copy __pycache__
    import raspi

START, SIZE = 2048, 16384  # sectors


@unittest.skipUnless(shutil.which("mformat"), "needs mtools")
class ImageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.stage = self.tmp / "stage"
        (self.stage / "t3os/root/etc").mkdir(parents=True)
        (self.stage / "t3os/late.sh").write_text("late\n")
        (self.stage / "t3os/authorized_keys").write_text("key\n")
        (self.stage / "t3os/authorized_keys").chmod(0o600)

    def image(self, kind=0x0C):
        """An image with a FAT partition of this kind, and the files that Ubuntu has there."""
        plain, packed = self.tmp / "ubuntu.img", self.tmp / "ubuntu.img.xz"
        table = bytearray(512)
        table[446 + 4] = kind
        struct.pack_into("<II", table, 446 + 8, START, SIZE)
        table[510:] = b"\x55\xaa"
        with open(plain, "wb") as file:
            file.write(table)
            file.truncate((START + SIZE + 2048) * 512)
            file.seek(-4, os.SEEK_END)
            file.write(b"last")
        if kind == 0x0C:
            drive = f"{plain}@@{START * 512}"
            (self.tmp / "cmdline.txt").write_text("root=LABEL=writable rootwait\n")
            (self.tmp / "user-data").write_text("#cloud-config\nchpasswd: ubuntu\n")
            for command in (["mformat", "-i", drive, "-T", str(SIZE), "-h", "16", "-s", "32", "::"],
                            ["mmd", "-i", drive, "::/current"],
                            ["mcopy", "-i", drive, str(self.tmp / "cmdline.txt"), "::/current/cmdline.txt"],
                            ["mcopy", "-i", drive, str(self.tmp / "user-data"), "::/user-data"]):
                subprocess.run(command, check=True, env={**os.environ, "MTOOLS_SKIP_CHECK": "1"})
        packed.write_bytes(lzma.compress(plain.read_bytes(), preset=0))
        return packed

    def build(self, source, name="Test", flags=""):
        out = self.tmp / "t3os.img"
        hash_file = self.tmp / "hash"
        hash_file.write_text("$6$salt$hash\n")
        # build.sh gives the password hash as file 3, so that no other user can see it.
        script = 'exec python3 "$@" 3<"$HASH"'
        result = subprocess.run(["sh", "-c", script, "sh", STICK / "raspi.py", source, out, self.stage, "tester", name, "Europe/Berlin"],
                                env={**os.environ, "HASH": str(hash_file), "EXTRA_CMDLINE": flags}, capture_output=True, text=True)
        return out, result

    def read(self, image, name):
        return subprocess.run(["mtype", "-i", f"{image}@@{START * 512}", f"::/{name}"], check=True, stdout=subprocess.PIPE,
                              env={**os.environ, "MTOOLS_SKIP_CHECK": "1"}).stdout

    def test_the_boot_partition_gets_the_setup(self):
        name = "Zoë \"T\" 'x' 🙂 $HOME"
        image, result = self.build(self.image(), name, "console=ttyAMA0")
        self.assertEqual(result.returncode, 0, result.stderr)
        head, _, body = self.read(image, "user-data").decode().partition("\n")
        config = json.loads(body)
        (user,) = config["users"]  # and not the user `ubuntu` with its known password
        self.assertEqual((head, user["name"], user["gecos"], user["passwd"]), ("#cloud-config", "tester", name, "$6$salt$hash"))
        self.assertEqual(config["timezone"], "Europe/Berlin")
        self.assertFalse(config["ssh_pwauth"])
        self.assertEqual((config["growpart"]["mode"], config["resize_rootfs"]), ("off", False))
        flags = self.read(image, "current/cmdline.txt").decode()
        self.assertEqual(flags.count("\n"), 1, "the firmware reads only one line")
        self.assertEqual(flags.split()[:2], ["root=LABEL=writable", "rootwait"])
        self.assertEqual(flags.split()[-1], "console=ttyAMA0")

        (self.tmp / "t3os.tar.gz").write_bytes(self.read(image, "t3os.tar.gz"))
        with tarfile.open(self.tmp / "t3os.tar.gz") as archive:
            members = {member.name: member for member in archive}
        self.assertTrue({"t3os/late.sh", "t3os/root/etc"} <= members.keys())
        self.assertEqual({(m.uid, m.gid, m.uname) for m in members.values()}, {(0, 0, "root")})
        self.assertEqual(members["t3os/authorized_keys"].mode, 0o600)

    def test_the_rest_of_the_image_stays(self):
        image, _ = self.build(self.image())
        self.assertEqual(image.stat().st_size, (self.tmp / "ubuntu.img").stat().st_size)
        self.assertEqual(image.read_bytes()[:START * 512], (self.tmp / "ubuntu.img").read_bytes()[:START * 512])
        self.assertEqual(image.read_bytes()[-4:], b"last")

    def test_another_image_stops_the_build(self):
        _, result = self.build(self.image(kind=0xEE))  # GPT, such as an ISO or the image of another board
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("does not start with a boot partition", result.stderr)


class UserDataTests(unittest.TestCase):
    def test_a_failed_setup_shows_on_the_screen(self):
        with tempfile.TemporaryDirectory() as tmp:
            # The paths of the Pi, moved into a folder. There is no tarball, so the setup fails.
            setup = raspi.SETUP.replace("/run/", f"{tmp}/").replace("/etc/issue", f"{tmp}/issue").replace("agetty --reload", ":")
            subprocess.run(["sh", "-c", setup], stderr=subprocess.DEVNULL, check=True)
            self.assertIn("the setup FAILED", Path(tmp, "issue").read_text())

    def test_cloud_init_gets_a_script_for_every_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, body = raspi.user_data("tester", "Test", "UTC", "x").partition("\n")
            (command,) = json.loads(body)["bootcmd"]
            for _ in range(2):
                subprocess.run([part.replace("/var/lib/cloud", tmp) if i == 2 else part for i, part in enumerate(command)], check=True)
            script = Path(tmp, "scripts/per-boot/t3os")
            self.assertEqual(script.read_text(), raspi.SETUP)
            self.assertTrue(script.read_text().startswith("#!/bin/sh\n"))
            self.assertTrue(os.access(script, os.X_OK))


if __name__ == "__main__":
    unittest.main()
