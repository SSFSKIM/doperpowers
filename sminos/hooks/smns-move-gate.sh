# shellcheck shell=bash
# Sourced by the hooks beside it, which hand it their payload: whether the
# session may act on this machine (docs/doperpowers/specs/2026-12-26-session-move-design.md,
# D8 and D9). `smns_held "$home" "$input"` succeeds where it may not, and the
# hook then says and writes nothing:
# - its move is still to be decided: the gate file is there
#   ($home/gate/<session>/closed). The SessionStart payload is kept beside
#   it, and the module runs the start hooks with it once the gate opens
#   (hooks/mods/move-gate.tsx, startWords).
# - its marker ($home/moved/<session>.json, sminos_marker.py) says that it
#   lives elsewhere: `smns_lives` is then the machine's name. Or that a move of
#   it is under way, and no gate of that move's is here (a process someone
#   started by hand).
# Bash alone: a session no move ever touched costs two stats.
smns_held() {
  local home=$1 input=$2 sid marker tmp
  smns_lives=
  sid=${input#*\"session_id\":}
  [[ $sid != "$input" ]] || return 1
  sid=${sid#"${sid%%[![:space:]]*}"}
  sid=${sid#\"}
  sid=${sid%%\"*}
  [[ $sid =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] || return 1
  if [[ -e $home/gate/$sid/closed ]]; then
    if [[ $input =~ \"hook_event_name\":[[:space:]]*\"SessionStart\" ]]; then
      tmp=$home/gate/$sid/.start.$$
      printf '%s' "$input" > "$tmp" 2>/dev/null && mv -f "$tmp" "$home/gate/$sid/start.json" 2>/dev/null
    fi
    return 0
  fi
  [[ -e $home/moved/$sid.json ]] || return 1
  IFS= read -r -d '' marker < "$home/moved/$sid.json"
  if [[ $marker =~ \"state\":[[:space:]]*\"away\" ]]; then
    [[ $marker =~ \"machine\":[[:space:]]*\{[^}]*\"name\":[[:space:]]*\"([^\"\\]*)\" ]] && smns_lives=${BASH_REMATCH[1]}
    smns_lives=${smns_lives:-another machine}
    return 0
  fi
  [[ $marker =~ \"state\":[[:space:]]*\"gated\" || ( $marker =~ \"state\":[[:space:]]*\"moving\" && $marker =~ \"cut\": ) ]] || return 1
  [[ ! -e $home/gate/$sid/gate.json ]]
}
