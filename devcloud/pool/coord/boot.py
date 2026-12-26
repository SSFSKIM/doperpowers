"""A new machine's first minutes: the key it joins the tailnet with, and the script cloud-init runs once as root."""

import json
import shlex
import urllib.parse
import urllib.request

from .. import wire

TAILSCALE = "https://api.tailscale.com/api/v2"
TAG = "tag:devcloud-worker"
METADATA = "http://metadata.google.internal/computeMetadata/v1/instance/attributes/devcloud-join"


def join_key(secret):
    """A key for one machine, good for an hour: the machine is forgotten by the tailnet once it has been off for a while, so that nothing
    has to be removed there. The long-lived secret, which can do no more than this, never leaves the coordinator."""
    def ask(path, data, **headers):
        with urllib.request.urlopen(urllib.request.Request(TAILSCALE + path, data=data, headers=headers), timeout=30) as answer:
            return json.load(answer)
    token = ask("/oauth/token", urllib.parse.urlencode({"client_id": secret.split("-")[2], "client_secret": secret}).encode())["access_token"]
    asked = {"expirySeconds": 3600, "description": "pool worker", "capabilities": {"devices": {"create": {
        "reusable": False, "ephemeral": True, "preauthorized": True, "tags": [TAG]}}}}
    return ask("/tailnet/-/keys", json.dumps(asked).encode(), Authorization=f"Bearer {token}", **{"Content-Type": "application/json"})["key"]


def script(name, url, token, ssh_keys, spec, key, self_stop=True):
    config = json.dumps({"coordinator": url, "name": name, "token": token, **({"self_stop": 3600} if self_stop else {})})
    q = shlex.quote
    return f"""#!/bin/bash
# Made by the devcloud pool: {name}. Runs once.
exec >>/var/log/devcloud-pool.log 2>&1
set -xeuo pipefail
export DEBIAN_FRONTEND=noninteractive HOME=/root
url={q(url)}
tell() {{
  set +x
  tail -c 1500 /var/log/devcloud-pool.log | python3 -c 'import json,sys; print(json.dumps({{"text": sys.stdin.read()}}))' >/run/trouble.json
  curl -sS -m 20 -H "Authorization: Bearer $(cat /root/.devcloud-pool)" -H 'X-Devcloud-Wire: {wire.WIRE}' --data-binary @/run/trouble.json "$url/v1/runner/trouble" || true
}}
trap tell ERR
set +x
umask 077
printf %s {q(token)} >/root/.devcloud-pool
printf %s {q(key)} >/root/.devcloud-join
umask 022
set -x
id dev || useradd -m -s /bin/bash dev
echo 'dev ALL=(ALL) NOPASSWD:ALL' >/etc/sudoers.d/90-devcloud-pool
install -d -m 700 -o dev -g dev /home/dev/.ssh
cat >/home/dev/.ssh/authorized_keys <<'KEYS'
{chr(10).join(ssh_keys)}
KEYS
chown dev:dev /home/dev/.ssh/authorized_keys; chmod 600 /home/dev/.ssh/authorized_keys
loginctl enable-linger dev
printf 'net.core.default_qdisc=fq\\nnet.ipv4.tcp_congestion_control=bbr\\n' >/etc/sysctl.d/90-devcloud-pool.conf
modprobe tcp_bbr || true; sysctl --system >/dev/null || true
mkdir -p /etc/systemd/system/user-$(id -u dev).slice.d
printf '[Slice]\\nMemoryMax=94%%\\n' >/etc/systemd/system/user-$(id -u dev).slice.d/devcloud-pool.conf
systemctl daemon-reload
again() {{ for n in 1 2 3 4 5 6; do "$@" && return; sleep $((n * 5)); done; "$@"; }}
command -v curl >/dev/null || {{ again apt-get update; again apt-get install -y curl; }}
command -v tailscale >/dev/null || again bash -c 'curl -fsSL https://tailscale.com/install.sh | sh'
cat >/usr/local/sbin/devcloud-pool-join <<'JOIN'
#!/bin/bash
# At every boot: joins the tailnet again when it has forgotten this machine, with the key the coordinator put in the instance's metadata.
for n in $(seq 60); do
  state=$(tailscale status --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["BackendState"])')
  [ "$state" = Running ] && exit 0
  if [ "$state" = NeedsLogin ] || [ "$state" = Stopped ]; then
    umask 077
    [ -s /root/.devcloud-join ] || curl -fsS -m 5 -H 'Metadata-Flavor: Google' {METADATA} >/root/.devcloud-join
    tailscale up --auth-key=file:/root/.devcloud-join --advertise-tags={TAG} --accept-dns=false --accept-routes=false --hostname={q(name)} --timeout=60s && rm -f /root/.devcloud-join && exit 0
    rm -f /root/.devcloud-join
  fi
  sleep 5
done
exit 1
JOIN
chmod 755 /usr/local/sbin/devcloud-pool-join
cat >/etc/systemd/system/devcloud-pool-join.service <<'UNIT'
[Unit]
After=tailscaled.service network-online.target
Wants=network-online.target
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/devcloud-pool-join
[Install]
WantedBy=multi-user.target
UNIT
/usr/local/sbin/devcloud-pool-join
systemctl daemon-reload; systemctl enable devcloud-pool-join.service
{setup(spec)}
app=/home/dev/.local/share/devcloud-pool
sudo -u dev mkdir -p "$app/app"
set +x
again curl -fsS -m 60 -H "Authorization: Bearer $(cat /root/.devcloud-pool)" -H 'X-Devcloud-Wire: {wire.WIRE}' "$url/v1/runner/app" -o /run/devcloud-app.tgz
(umask 077; printf %s {q(config)} >/run/devcloud-config.json)
install -m 600 -o dev -g dev /run/devcloud-config.json "$app/config.json"; rm /run/devcloud-config.json
set -x
tar -xzf /run/devcloud-app.tgz -C "$app/app"; chown -R dev:dev "$app"
sudo -u dev env XDG_RUNTIME_DIR=/run/user/$(id -u dev) bash -c "cd $app/app && python3 -m pool.runner install"
"""


def setup(spec):
    """The kind's own preparation, as the person wrote it. Its programs may be of any shell."""
    text = spec.get("setup")
    if not text:
        return ""
    end = "DEVCLOUD_POOL_SETUP"
    return f"cat >/root/devcloud-setup <<'{end}'\n{text.rstrip()}\n{end}\nchmod 700 /root/devcloud-setup\n/root/devcloud-setup"
