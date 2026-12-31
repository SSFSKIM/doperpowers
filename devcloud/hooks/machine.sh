#!/usr/bin/env bash
# SessionStart hook: what is different about the machine this session runs on. A cloud host has the home path and the CLAUDE.md of the
# person's Mac, so nothing else tells a session there, least of all one that was moved from the Mac, which of the paths and tools it knows
# are missing, and where they are. Two parts:
# - what this script finds out here: the machine's name, system and size, what a Linux machine lacks, and, from the transcript, the machine
#   that the session ran on until now, if that was another;
# - the profile's machines.md, as the person wrote it: what lives where. In a heading a word that is this machine's name marks its section
#   (`## desk (Desk-1)`, `## cloud hosts (dc-*)`).
# A Mac without a machines.md hears nothing. A failure prints nothing and never blocks a start: every path exits 0. Runs on macOS's bash 3.2.
set -uo pipefail
[[ -n ${SMNS_INTERNAL:-} ]] && exit 0
IFS= read -r -d '' input
told=${DEVCLOUD_PROFILE:-$HOME/.claude/devcloud}/machines.md
os=$(uname -s)
[[ -r $told || $os == Linux ]] || exit 0

if [[ $os == Darwin ]]; then
  host=$(scutil --get LocalHostName 2>/dev/null) || host=$(hostname -s)
  cores=$(sysctl -n hw.ncpu) gb=$(($(sysctl -n hw.memsize) / 1073741824)) system=macOS
else
  host=$(hostname -s 2>/dev/null) || host=$(uname -n)
  cores=$(nproc) system=Linux
  gb=$(awk '/^MemTotal/ {printf "%.0f", $2 / 1048576}' /proc/meminfo)
fi

name=$host text=
if [[ -r $told ]]; then
  while IFS= read -r line || [[ -n $line ]]; do
    if [[ $line == '## '* ]]; then
      set -f
      # shellcheck disable=SC2086 # split into words on purpose
      for word in $(printf '%s' "${line#\#\# }" | tr -c 'A-Za-z0-9*._-' ' '); do
        # shellcheck disable=SC2053 # a pattern on purpose
        if [[ $word == *[A-Za-z0-9]* && $host == $word ]]; then
          if [[ $word != *'*'* ]]; then name=${line#\#\# } name=${name%%[ :,]*}; fi
          line+=' (this machine)'
          break
        fi
      done
      set +f
    fi
    text+=$line$'\n'
  done <"$told"
fi

kind=
[[ -d ${DEVCLOUD_ETC:-/etc/devcloud} ]] && kind='a cloud host, '
printf 'devcloud: this session runs on %s, %s%s %s, %s processors, %s GB of memory.\n' "$name" "$kind" "$system" "$(uname -m)" "$cores" "$gb"

if [[ $input =~ \"transcript_path\":[[:space:]]*\"([^\"\\]+)\" && -r ${BASH_REMATCH[1]} ]]; then
  before=$(LC_ALL=C grep -a '"type":"hook_success"' "${BASH_REMATCH[1]}" | LC_ALL=C grep -a '"hookEvent":"SessionStart"' |
    LC_ALL=C grep -ao '"content":"devcloud: this session runs on [^,"]*' | tail -n 1)
  before=${before##* runs on }
  [[ -z $before || $before == "$name" ]] ||
    printf 'Until now it ran on %s: files outside git, processes and background jobs that you know from there stayed there.\n' "$before"
fi

if [[ $os == Linux ]]; then
  lacks='Metal, Xcode, macOS apps'
  command -v nvidia-smi >/dev/null || lacks+=', an NVIDIA card'
  command -v google-chrome >/dev/null || lacks+=", the person's signed-in browser"
  command -v cua >/dev/null || lacks+=', cua'
  printf 'Not on it: %s.\n' "$lacks"
fi
[[ -z $text ]] || printf '\n%s' "$text"
exit 0
