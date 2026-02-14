#!/usr/bin/env bash
# shell hook for agent-workspace-lock
# source this file in your interactive shell

AGENT_WORKSPACE_LOCK_CMD="${AGENT_WORKSPACE_LOCK_CMD:-agent-workspace-lock}"
AGENT_WORKSPACE_LOCK_ENABLED="${AGENT_WORKSPACE_LOCK_ENABLED:-1}"

_agent_workspace_lock_enabled() {
  [ "${AGENT_WORKSPACE_LOCK_ENABLED}" = "1" ]
}

_agent_workspace_lock_wrap() {
  if _agent_workspace_lock_enabled; then
    command ${AGENT_WORKSPACE_LOCK_CMD} guard -- "$@"
  else
    command "$@"
  fi
}

agent_space_lock_run() {
  _agent_workspace_lock_wrap "$@"
}

apply_patch(){
  _agent_workspace_lock_wrap apply_patch "$@"
}

git(){
  _agent_workspace_lock_wrap git "$@"
}

cp(){
  _agent_workspace_lock_wrap cp "$@"
}

mv(){
  _agent_workspace_lock_wrap mv "$@"
}

rm(){
  _agent_workspace_lock_wrap rm "$@"
}

mkdir(){
  _agent_workspace_lock_wrap mkdir "$@"
}

rmdir(){
  _agent_workspace_lock_wrap rmdir "$@"
}

ln(){
  _agent_workspace_lock_wrap ln "$@"
}

touch(){
  _agent_workspace_lock_wrap touch "$@"
}

chmod(){
  _agent_workspace_lock_wrap chmod "$@"
}

chown(){
  _agent_workspace_lock_wrap chown "$@"
}

chgrp(){
  _agent_workspace_lock_wrap chgrp "$@"
}

install(){
  _agent_workspace_lock_wrap install "$@"
}

truncate(){
  _agent_workspace_lock_wrap truncate "$@"
}

sed(){
  _agent_workspace_lock_wrap sed "$@"
}

perl(){
  _agent_workspace_lock_wrap perl "$@"
}

type tee >/dev/null 2>&1 && tee(){
  _agent_workspace_lock_wrap tee "$@"
}

# helper to refresh wrapper after toggling AGENT_WORKSPACE_LOCK_ENABLED
agent_workspace_lock_refresh(){
  source "${BASH_SOURCE[0]}"
}
