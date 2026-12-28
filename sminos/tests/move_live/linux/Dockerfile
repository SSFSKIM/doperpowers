# A Linux machine of the live rig (../container.py builds and runs it, ../README.md says what for): the same user, uid and
# home path as the machine that runs it, /private/tmp as a link to /tmp as every Linux machine that takes sessions has it,
# and the engine's own build for this system. No key and no token is in any layer: what the machine needs of them comes
# through `docker exec` into memory once it runs.
FROM ubuntu:24.04

ARG RIG_USER
ARG RIG_UID
ARG RIG_HOME
ARG RIG_ENGINE

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        ca-certificates curl e2fsprogs git less locales nodejs npm openssh-client openssh-server perl procps python3 \
        rsync tzdata xfsprogs zsh \
    && rm -rf /var/lib/apt/lists/* /etc/ssh/ssh_host_* \
    && locale-gen en_US.UTF-8

# The home is a real folder, since the engine names a project's folder by the resolved path. `*` for a password: none
# fits, and sshd does not take the account for a locked one.
RUN : "${RIG_USER:?}" "${RIG_UID:?}" "${RIG_HOME:?}" \
    && mkdir -p "$(dirname "$RIG_HOME")" /private \
    && ln -s /tmp /private/tmp \
    && useradd --create-home --home-dir "$RIG_HOME" --uid "$RIG_UID" --user-group --shell /usr/bin/zsh --password '*' "$RIG_USER"

RUN : "${RIG_ENGINE:?}" \
    && case "$(uname -m)" in aarch64) build=linux-arm64 ;; x86_64) build=linux-x64 ;; *) exit 1 ;; esac \
    && from="https://downloads.claude.ai/claude-code-releases/$RIG_ENGINE" \
    && mkdir /opt/claude \
    && curl -fsSL -o /opt/claude/claude "$from/$build/claude" \
    && curl -fsSL -o /tmp/manifest.json "$from/manifest.json" \
    && sum="$(python3 -c 'import json, sys; print(json.load(open("/tmp/manifest.json"))["platforms"][sys.argv[1]]["checksum"])' "$build")" \
    && echo "$sum  /opt/claude/claude" | sha256sum -c - \
    && rm /tmp/manifest.json \
    && chmod 755 /opt/claude/claude

COPY sshd_config /etc/ssh/rig_sshd_config
COPY --chmod=755 machine.sh /usr/local/sbin/rig-machine
CMD ["/usr/local/sbin/rig-machine"]
