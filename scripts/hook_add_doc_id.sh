#!/bin/bash
# Claude Code post-tool-use hook: auto-add doc_id to newly written .md files.

if [ "$CLAUDE_TOOL_NAME" != "Write" ]; then
  exit 0
fi

# Parse file_path from JSON args
FILE_PATH=$(echo "$CLAUDE_TOOL_ARGS_JSON" | python3 -c "import sys, json; print(json.load(sys.stdin).get('file_path', ''))")

if [[ "$FILE_PATH" == *.md ]]; then
  python3 "$(dirname "$0")/hook_doc_id_single.py" "$FILE_PATH"
fi
