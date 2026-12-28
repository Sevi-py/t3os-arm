# ARM computers

t3os runs on computers with a 64-bit ARM processor. This page has only what is different there.
The rest of the [README](../README.md) counts too.

| Computer | What you make | `T3OS_TARGET` |
|---|---|---|
| Raspberry Pi 4 and 5 | An SD card or SSD that stays in the Pi | `raspi` |
| Radxa ROCK 5B and 5B+ | A USB stick. The board [needs a boot firmware](#radxa-rock-5b) first | `arm64` |
| Other boards and mini PCs with UEFI, or with U-Boot in their flash memory | A USB stick | `arm64` |
| Virtual machines on a Mac with Apple silicon, or on another ARM computer | An ISO | `arm64` |

**You also need:** 8 GB of RAM, and 128 GB of disk or more. Use an SSD if you can. An SD card is
slow, and agents write a lot, so it can wear out.

**What does not work:**

- Boards that start only with an image from their maker, and not with Ubuntu's own Linux. t3os
  installs normal Ubuntu, so Ubuntu's Linux must have the drivers of the board.
- Raspberry Pi 3 and older, and the Zero models. They have too little memory.
- Macs with Apple silicon, except in a virtual machine.
- 32-bit ARM processors.

## Raspberry Pi

A Raspberry Pi has no UEFI, so it cannot run the installer from a USB stick. `build.sh` changes
Ubuntu's own image for the Raspberry Pi instead, and that is already the finished system.

1. Do [steps 1 and 2](setup-by-hand.md) of the setup. The tools are other ones: on a Mac,
   `brew install mtools`, and on Ubuntu, `sudo apt install python3 curl mtools xz-utils`. Add this
   line to `build.env`:

   ```sh
   T3OS_TARGET=raspi
   ```

2. Connect the SD card or the SSD to your computer. An SSD for the Pi needs a USB adapter for
   this. **It gets erased.**
3. Build the image and write it, as in [step 3](setup-by-hand.md#3-make-the-stick). `flash.sh`
   also takes an SD card.

   ```sh
   T3OS_CONFIG=~/.config/t3os/build.env stick/build.sh
   stick/flash.sh disk4
   ```

4. Put the card or SSD into the Pi, connect Ethernet if you can, and turn it on. Leave it in: it
   is the disk of the Pi. There is no countdown and no ERASE.
5. The Pi sets itself up and restarts two or three times. Do not turn it off before `ready`. Go on with
   [step 5](setup-by-hand.md#5-connect).

- **Only one disk.** Disconnect every other disk or card that has Ubuntu or t3os on it. All images
  have the same names inside, so the Pi could mix them up. First boot stops when it sees two.
- **To start from an SSD,** the Pi's own boot settings must allow it. If the Pi does not start,
  run `sudo rpi-eeprom-config --edit` on any system on that Pi, and set `BOOT_ORDER=0xf416`. That
  tries NVMe, then the SD card, then USB.
- **Power:** use the power supply for your model. With a weak one, an SSD can disappear.
- **The keys of the PC are on the card** until its first starts are over. Then the Pi removes them from the
  part that other computers can read.
- **The disk:** `/` gets half of it, at most 100 GiB. The rest is swap, T3 Code data and `/home`,
  as [on a PC](../stick/README.md#storage).
- **The kernel** is Ubuntu's own for the Raspberry Pi (Linux 7.0), and not 7.3.

## Radxa ROCK 5B

The board is new from the factory without a firmware that can start Ubuntu's installer. You write
one to its small flash memory (SPI NOR) one time.

**Which board is it?** The name is printed on the board. On a system that runs on it,
`cat /proc/device-tree/model` prints it. ROCK 5B and 5B+ need different firmware.

| Board | Firmware |
|---|---|
| ROCK 5B | [EDK2 UEFI v1.1](https://github.com/edk2-porting/edk2-rk3588/releases/tag/v1.1): `rock-5b_UEFI_Release_v1.1.img` |
| ROCK 5B+ | [U-Boot](https://docs.u-boot.org/en/latest/board/rockchip/rockchip.html), v2025.01 or newer: the file `u-boot-rockchip-spi.bin`. The UEFI above has no device tree of this board for Ubuntu's Linux |

**Write the firmware.** The easy way needs an SD card with any Linux that starts on the board, such
as Radxa's own. Start it, copy the firmware file to it, and check that `cat /proc/mtd` shows one
flash memory. Then, on the board:

```sh
sudo dd if=rock-5b_UEFI_Release_v1.1.img of=/dev/mtdblock0 bs=4K conv=fsync
sudo cmp rock-5b_UEFI_Release_v1.1.img /dev/mtdblock0
```

`cmp` must print nothing, or only `EOF on rock-5b_UEFI_Release_v1.1.img`. If it prints `differ`, do
not turn the board off, and write the file again. Without such a system, write it from your computer over USB:
[Radxa's guide](https://docs.radxa.com/en/rock5/rock5b/low-level-dev/install-os/rkdevtool_spi). A
wrong firmware does not destroy the board. That guide can always write another one.

**Install t3os.**

1. Turn the board off. Remove the SD card and the eMMC module. An old boot program on one of them
   can start in place of the new firmware.
2. Put an NVMe SSD into the board. t3os installs there.
3. Make the stick with [steps 1 to 3](setup-by-hand.md), and this line in `build.env`:

   ```sh
   T3OS_TARGET=arm64
   ```

4. Plug the stick into a USB-A port, connect Ethernet and a screen, and turn the board on. If
   the stick does not start by itself in UEFI, press Esc and choose it in **Boot Manager**. Then go on with [step 4](setup-by-hand.md#4-install). U-Boot tries
   the SSD before the stick, so with an old system on the SSD, erase the SSD first.
5. Take the stick out when the screen goes black after the install. U-Boot can start the stick again.
   Then the installer says that the disk is not empty, and erases nothing. Take the stick out and
   restart.

- **Power:** the USB-C port only takes power. Some USB-C chargers make the board restart again and
  again. Use Radxa's 30 W supply (65 W for the 5B+), or one that always gives 12 V.
- **No picture:** wait. Some screens stay black with the Linux 7.0 of the installer, and the
  install goes on. If the SSD is empty, it needs no key. `stick/wait.sh` on your computer shows
  when the board is on the network.
- **The board stops in UEFI** with `Synchronous Exception`: open **Device Manager**, and turn off
  **EFI Memory Attribute Protocol**.

## Other boards

Two things must be true:

1. **Ubuntu 26.04's own Linux supports the board.** Look for its device tree:
   `ls /usr/lib/firmware/*/device-tree/*/ | grep <board>` on an ARM computer with Ubuntu. With
   UEFI and ACPI, as on servers, it needs none.
2. **It has UEFI, or a new U-Boot,** in its own flash memory. The U-Boot must give Linux a device
   tree and start `EFI/BOOT/BOOTAA64.EFI` from a USB drive. New versions do.

If the ARM server installer of [Ubuntu 26.04](https://ubuntu.com/download/server/arm) starts on
the board, so does the one of t3os.

## Virtual machines

Follow [Try it in a virtual machine](setup-by-hand.md#try-it-in-a-virtual-machine) with
`T3OS_TARGET=arm64`. Choose an ARM machine with UEFI. On a Mac with Apple silicon, UTM uses QEMU, the
program that we tested with. We did not try UTM itself, Parallels or VMware Fusion.

## Known catches

- **The first start downloads more** than on an Intel or AMD PC: this fork has no release yet, so
  there is no [package layer](../stick/README.md#package-layer) to download. Plan 10 to 30 minutes, and
  more with an SD card.
- **The Raspberry Pi 4 has an old kind of processor** (ARMv8.0). Some programs for ARM need a newer
  one and stop with `Illegal instruction`. All tools that t3os installs were started on an
  emulated one.
- **Programs for Intel processors do not run.** Some projects have no files for ARM. Agents can
  build those, or run them with `qemu-user`, which is slow.

## What was tested

Nobody has installed this on a real board yet. If you do, please open an
[issue](https://github.com/Sevi-py/t3os-arm/issues) and say how it went.

The tests so far ran on GitHub's ARM computers and in virtual machines:
[ARM test](https://github.com/Sevi-py/t3os-arm/actions/workflows/arm64.yml) shows the newest result. It

- installs t3os with UEFI, with U-Boot, and from the image for the Raspberry Pi, on an emulated
  processor of the kind in the Raspberry Pi 5 and the ROCK 5B
- starts each tool, also on an emulated processor of the kind in the Raspberry Pi 4.

A virtual machine cannot show if the firmware, the power supply, HDMI, Wi-Fi, or the hardware
watchdog of a real board works.
