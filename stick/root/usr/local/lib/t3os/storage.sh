#!/bin/bash
# Sourced by t3os-firstboot. Only allocate from the volume group that holds /.
# Leave other disks alone, even when the user chose ERASE. Another disk can have an
# ubuntu-vg of its own, from an older Ubuntu or t3os. The installer then calls the
# new group ubuntu-vg-1.
vg_gib() {
  vgs --noheadings --nosuffix --units b -o "$1" "$vg" | awk '{print int($1 / 1073741824)}'
}

# The image for a Raspberry Pi has / in the last partition, with the rest of the disk free
# behind it. Give / the size that Ubuntu's installer uses on a PC: half of the disk, at most
# 100 GiB. The rest becomes a volume group. Each step can run again after a power cut.
make_volume_group() {
  local root=$1 disk number part size group
  disk=$(lsblk -no PKNAME "$root")
  number=$(<"/sys/class/block/${root##*/}/partition")
  part=/dev/$disk$([[ $disk != *[0-9] ]] || echo p)$((number + 1))
  # Each of these images has the same labels and the same name for its volume group. With an old
  # one connected, Linux can take / from one disk and /home from the other.
  group=$(pvs --noheadings -o pv_name -S "vg_name=$vg" | tr -d ' ')
  if [[ -n $group && $group != "$part" || $(blkid -c /dev/null -t LABEL=writable -o device | wc -l) -gt 1 ]]; then
    echo "another disk has Ubuntu or t3os on it. Turn off, disconnect that disk, and start again"
    return 1
  fi
  [[ -z $group ]] || return 0
  size=$(($(blockdev --getsize64 "/dev/$disk") / 1073741824 / 2))
  ((size <= 100)) || size=100
  if (($(blockdev --getsize64 "$root") > size * 1073741824)); then
    echo "the system already fills the disk. Write the t3os image to it again"
    return 1
  fi
  if [[ ! -b $part ]]; then
    # The kernel refuses to read the table again while / is in use, so tell it each change.
    echo ",${size}G" | sfdisk --no-reread --no-tell-kernel --force -N "$number" "/dev/$disk"
    echo ",,V" | sfdisk --no-reread --no-tell-kernel --force --append "/dev/$disk"
    partx -u "/dev/$disk"
    udevadm settle
  fi
  resize2fs "$root"
  # An SD card can have old data there.
  wipefs -a "$part"
  pvcreate -ff -y "$part"
  vgcreate "$vg" "$part"
}

make_swap() {
  local ram disk size
  ram=$(awk '/^MemTotal/ { print int($2 / 1048576 + 0.99) }' /proc/meminfo)
  disk=$(vg_gib vg_size)
  size=$((ram > 32 ? ram : 32))
  # On a small disk, /home needs the space more. The doctor has the same rule.
  ((size <= disk / 8)) || size=$((disk / 8))
  lvs "$vg/swap" &>/dev/null || lvcreate -y -n swap -L "${size}g" "$vg"
  [[ $(blkid -s TYPE -o value "/dev/$vg/swap") == swap ]] || mkswap -L swap "/dev/$vg/swap"
}

# On a retry the LV can already exist, even if the next mkfs or mount failed.
make_data_volumes() {
  local size free
  lvs "$vg/home" &>/dev/null && return 0
  free=$(vg_gib vg_free)
  # T3 Code's data gets a quarter of the space, 32 to 128 GiB, so a full /home
  # cannot stop its database. A small disk has one volume.
  if ((free >= 64)) && ! lvs "$vg/t3" &>/dev/null; then
    size=$((free / 4))
    ((size >= 32)) || size=32
    ((size <= 128)) || size=128
    lvcreate -y -n t3 -L "${size}g" "$vg"
  fi
  lvcreate -y -n home -l 100%FREE "$vg"
}

# nofail keeps SSH available for repairs. Order the mounts before the
# lingering user manager, which starts T3 Code without waiting for a login.
mount_storage() {
  local source=$1 target=$2 type=$3 opts=$4
  # An unmounted directory belongs to root. A missing mount must not
  # silently start a second database.
  [[ -d $target ]] || mkdir -m 700 "$target"
  grep -Fq " $target " /etc/fstab ||
    echo "$source $target $type $opts,nofail,x-systemd.before=user@$uid.service 0 0" >>/etc/fstab
  mountpoint -q "$target" || mount "$target"
}

storage() {
  local vg root home=/home/${user:?} d tmp uid
  root=$(findmnt -no SOURCE /)
  if [[ $(lsblk -dno TYPE "$root") == part ]]; then
    vg=t3os
    make_volume_group "$root"
  else
    vg=$(lvs --noheadings -o vg_name "$root" | tr -d ' ')
  fi
  uid=$(id -u "$user")
  make_swap
  make_data_volumes
  grep -q "^/dev/$vg/swap " /etc/fstab || echo "/dev/$vg/swap none swap sw 0 0" >>/etc/fstab

  # /home is one XFS volume with no mounts between repos, worktrees and package
  # caches, because hard links do not work across mounts. The copy that stays
  # on the root volume keeps SSH working if this mount fails.
  [[ $(blkid -s TYPE -o value "/dev/$vg/home") == xfs ]] || mkfs.xfs -m reflink=1 -L home "/dev/$vg/home"
  if ! mountpoint -q /home; then
    tmp=$(mktemp -d)
    mount "/dev/$vg/home" "$tmp"
    cp -a /home/. "$tmp/"
    umount "$tmp"
    rmdir "$tmp"
  fi
  mount_storage "/dev/$vg/home" /home xfs noatime

  # T3 Code makes its update backups with reflinks, so the database and the
  # backups (runtime/db-backup) share this volume.
  if lvs "$vg/t3" &>/dev/null; then
    [[ $(blkid -s TYPE -o value "/dev/$vg/t3") == xfs ]] || mkfs.xfs -m reflink=1 -L t3 "/dev/$vg/t3"
    mount_storage "/dev/$vg/t3" /var/lib/t3 xfs noatime
    install -d -m 700 -o "$user" -g "$user" "$home/.t3"
    for d in userdata runtime; do
      # Never hide data. Only an empty folder can be from an interrupted setup.
      mountpoint -q "$home/.t3/$d" || [[ ! -e $home/.t3/$d ]] || rmdir "$home/.t3/$d"
      install -d -m 700 -o "$user" -g "$user" "/var/lib/t3/$d"
      mount_storage "/var/lib/t3/$d" "$home/.t3/$d" none bind,x-systemd.requires=/var/lib/t3
    done
  fi
  systemctl daemon-reload
  swapon -a
}
