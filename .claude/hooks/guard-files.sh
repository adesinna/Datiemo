#!/bin/bash
# Stops a subagent from editing files it does not own. Exit code 2 blocks the edit.
input=$(cat)
agent=$(jq -er '.agent_type // ""' <<<"$input") || { echo "Blocked: cannot read the hook input" >&2; exit 2; }
file=$(jq -r '.tool_input.file_path // .tool_input.notebook_path // ""' <<<"$input")
path=${file#"$CLAUDE_PROJECT_DIR"/}
if [[ $path == *..* ]]; then echo "Blocked: use a plain path" >&2; exit 2; fi

db='^api/(alembic/|app/models/|app/locks\.py$|app/services/places\.py$|tests/concurrency/)'
llm='^api/(app/services/llm/|tests/unit/llm/)'
e2e='^web/(e2e/|playwright\.config\.ts$)'
case $agent in
  tester)   [[ $path =~ $e2e || $path == api/tests/* || $path == web/tests/* ]] && exit 0 ;;
  llm)      [[ $path =~ $llm ]] && exit 0 ;;
  db)       [[ $path =~ $db ]] && exit 0 ;;
  backend)  [[ $path == api/* && ! $path =~ $db && ! $path =~ $llm ]] && exit 0 ;;
  frontend) [[ $path == web/* && $path != web/src/lib/api-types.ts && ! $path =~ $e2e ]] && exit 0 ;;
  *)        exit 0 ;;
esac
echo "Blocked: $path belongs to another agent. Report the change you need instead." >&2
exit 2
