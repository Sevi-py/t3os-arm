#!/usr/bin/env python3
"""Turns Ubuntu's image for the Raspberry Pi into a t3os image. build.sh runs this.

    raspi.py <ubuntu.img.xz> <output> <stage folder> <user> <full name> <time zone> 3<<<password-hash

A Raspberry Pi has no UEFI, so it cannot start Ubuntu's installer. Its image is already the
finished system disk. So this changes only the boot partition, which is FAT: it adds the t3os
files, and the answers for cloud-init. At the first start, cloud-init makes the user and runs
late.sh, which does the same as at the end of an install on a PC. Then the Pi restarts, and
first boot goes on as on every PC.

Needs mtools, and no root. Works on macOS and Linux.
"""
import json
import lzma
import os
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

FAT = (0x0B, 0x0C)
SETUP = """#!/bin/sh
mkdir -m 700 /run/t3os-setup &&
tar -xzf /boot/firmware/t3os.tar.gz -C /run/t3os-setup &&
sh /run/t3os-setup/t3os/late.sh raspi || {
printf '\\n  t3os: the setup FAILED. Turn this computer off, disconnect all other disks, and start it again.\\n  Log: /var/log/cloud-init-output.log\\n\\n' >>/etc/issue
agetty --reload; }
"""
PER_BOOT = "/var/lib/cloud/scripts/per-boot/t3os"


def unpack(source: Path, target: Path) -> None:
    # The xz program is several times faster than Python, but macOS does not have it.
    xz = shutil.which("xz") if source.suffix == ".xz" else None
    if xz:
        process = subprocess.Popen([xz, "-dcT0", str(source)], stdout=subprocess.PIPE)
        opened = process.stdout
    else:
        opened = lzma.open(source) if source.suffix == ".xz" else open(source, "rb")
    with opened as image, open(target, "wb") as out:
        while chunk := image.read(4 << 20):
            if chunk.count(0) == len(chunk):
                out.seek(len(chunk), os.SEEK_CUR)  # leave a hole
            else:
                out.write(chunk)
        out.truncate(out.tell())
    if xz and process.wait():
        sys.exit("build: could not unpack Ubuntu's image")


def boot_partition(image: Path) -> int:
    """Where the FAT partition starts, in bytes."""
    with open(image, "rb") as file:
        table = file.read(512)
    kind, start = table[446 + 4], struct.unpack_from("<I", table, 446 + 8)[0]
    if table[510:512] != b"\x55\xaa" or kind not in FAT:
        sys.exit("build: this image does not start with a boot partition for a Raspberry Pi")
    return start * 512


def user_data(user: str, name: str, zone: str, password_hash: str) -> str:
    config = {
        "hostname": "t3os",
        "timezone": zone,
        "locale": "en_US.UTF-8",
        # late.sh gives the user sudo and the SSH keys, and first boot locks this password unless
        # the build set one. The user `ubuntu` with its known password is not made.
        "users": [{"name": user, "gecos": name, "shell": "/bin/bash", "lock_passwd": False,
                   "groups": ["adm", "cdrom", "dip", "plugdev", "sudo"], "passwd": password_hash}],
        "ssh_pwauth": False,
        # storage.sh divides the disk. By default / takes all of it at every start.
        "growpart": {"mode": "off"},
        "resize_rootfs": False,
        # Not runcmd, which cloud-init never runs again after a power cut in the middle of it.
        # cloud-init does this at every start, and then runs the script, until late.sh turns it off.
        "bootcmd": [["sh", "-c", f"mkdir -p {PER_BOOT.rpartition('/')[0]} && printf %s \"$1\" >{PER_BOOT} && chmod 755 {PER_BOOT}",
                     "sh", SETUP]],
    }
    # YAML breaks an emoji that is written as two JSON escapes. See build.sh.
    escapes = {n: f"\\u{n:04x}" for n in (*range(0x7F, 0xA0), 0xFFFE, 0xFFFF)}
    return "#cloud-config\n" + json.dumps(config, ensure_ascii=False, indent=2).translate(escapes) + "\n"


def pack(stage: Path, target: Path) -> None:
    def root(info: tarfile.TarInfo) -> tarfile.TarInfo:
        info.uid = info.gid = 0
        info.uname = info.gname = "root"
        return info
    with tarfile.open(target, "w:gz", format=tarfile.GNU_FORMAT) as archive:
        archive.add(stage / "t3os", "t3os", filter=root)


def main() -> None:
    source, out, stage = (Path(arg) for arg in sys.argv[1:4])
    with open(3) as file:
        answers = user_data(*sys.argv[4:7], file.read().strip())
    print("build: unpacking Ubuntu's image", flush=True)
    unpack(source, out)
    drive = f"{out}@@{boot_partition(out)}"
    env = {**os.environ, "MTOOLS_SKIP_CHECK": "1"}
    with tempfile.TemporaryDirectory(dir=stage) as tmp:
        files = {"user-data": "user-data", "cmdline.txt": "current/cmdline.txt", "t3os.tar.gz": "t3os.tar.gz"}
        tmp = Path(tmp)
        (tmp / "user-data").write_text(answers, encoding="utf-8")
        pack(stage, tmp / "t3os.tar.gz")
        flags = subprocess.run(["mtype", "-i", drive, "::/current/cmdline.txt"], env=env, check=True,
                               stdout=subprocess.PIPE, text=True).stdout.split()
        # On a Pi, Linux can start without memory limits. t3os needs them for the agents.
        flags += ["cgroup_enable=memory", *os.environ.get("EXTRA_CMDLINE", "").split()]
        (tmp / "cmdline.txt").write_text(" ".join(flags) + "\n")
        for name, target in files.items():
            subprocess.run(["mcopy", "-o", "-i", drive, str(tmp / name), f"::/{target}"], env=env, check=True)


if __name__ == "__main__":
    main()
