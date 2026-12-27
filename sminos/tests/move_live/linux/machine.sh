#!/bin/sh
# What the rig's Linux machine does when it starts, as root under docker's init, which reaps what the rig leaves behind:
# the rig's root as a small filesystem of its own, so that it can be filled for real, then sshd once its keys are there.
# RIG_USER, RIG_ROOT, RIG_GB, RIG_FS and RIG_TZ come with `docker run` (../container.py).
set -eu

ln -snf "/usr/share/zoneinfo/$RIG_TZ" /etc/localtime
runuser -u "$RIG_USER" -- mkdir -p "$RIG_ROOT"
image="$(dirname "$RIG_ROOT")/disk.$RIG_FS"
if [ ! -e "$image" ]; then
    rm -f "$image.new"
    truncate -s "${RIG_GB}G" "$image.new"
    case "$RIG_FS" in
        ext4) mkfs.ext4 -q -m 0 "$image.new" ;;
        xfs) mkfs.xfs -q "$image.new" ;;   # makes instant copies, which ext4 does not
        *) echo "no such filesystem here: $RIG_FS" >&2; exit 1 ;;
    esac
    mv "$image.new" "$image"
fi
n=0
while [ "$n" -lt 32 ]; do   # a container's /dev is made once, and has the loop devices there were then
    [ -e "/dev/loop$n" ] || mknod -m 660 "/dev/loop$n" b 7 "$n"
    n=$((n + 1))
done
mount -o loop "$image" "$RIG_ROOT"
chown "$RIG_USER": "$RIG_ROOT"

mkdir -p /run/sshd
until [ -e /run/rig/ready ]; do sleep 0.2; done
exec /usr/sbin/sshd -D -e -f /etc/ssh/rig_sshd_config
