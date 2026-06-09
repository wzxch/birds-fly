#!/usr/bin/env python3
"""为单个 Markdown 文件添加 doc_id（如果还没有的话）."""

import sys
import re
import uuid
from pathlib import Path


def generate_doc_id():
    return str(uuid.uuid4()).replace("-", "")[:10]


def add_doc_id(content):
    doc_id = generate_doc_id()
    # 匹配 frontmatter，允许内容为空（如 ---\n---）
    match = re.search(r'^---\s*\n(.*?)\n?---', content, re.DOTALL)
    if match:
        end = match.end()
        frontmatter = match.group(1).strip()
        if frontmatter:
            new_fm = frontmatter + f'\ndoc_id: {doc_id}'
        else:
            new_fm = f'doc_id: {doc_id}'
        return content[:match.start()] + '---\n' + new_fm + '\n---' + content[end:], doc_id
    else:
        new_fm = f'---\ndoc_id: {doc_id}\n---\n\n'
        return new_fm + content, doc_id


def main(fp: str):
    path = Path(fp)
    if not path.exists() or path.suffix != '.md':
        return

    content = path.read_text(encoding='utf-8')
    fm_match = re.search(r'^---\s*\n(.*?)\n?---', content, re.DOTALL)
    if fm_match and 'doc_id:' in fm_match.group(1):
        return

    new_content, doc_id = add_doc_id(content)
    path.write_text(new_content, encoding='utf-8')
    print(f'[hook] added doc_id {doc_id} to {fp}')


if __name__ == '__main__':
    if len(sys.argv) > 1:
        main(sys.argv[1])
