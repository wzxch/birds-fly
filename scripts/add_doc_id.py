#!/usr/bin/env python3
"""为所有没有 doc_id 的 Markdown 文件自动生成并写入 doc_id."""

import os
import re
import uuid
from pathlib import Path

VAULT_ROOT = Path(__file__).resolve().parent.parent


def generate_doc_id():
    return str(uuid.uuid4()).replace("-", "")[:10]


def has_doc_id(content):
    match = re.search(r'^---\s*\n(.*?)\n---', content, re.DOTALL)
    if not match:
        return False
    frontmatter = match.group(1)
    return 'doc_id:' in frontmatter


def add_doc_id(content):
    doc_id = generate_doc_id()
    match = re.search(r'^---\s*\n(.*?)\n---', content, re.DOTALL)
    if match:
        end = match.end()
        frontmatter = match.group(1)
        new_fm = frontmatter.rstrip() + f'\ndoc_id: {doc_id}'
        return content[:match.start()] + '---\n' + new_fm + '\n---' + content[end:], doc_id
    else:
        new_fm = f'---\ndoc_id: {doc_id}\n---\n\n'
        return new_fm + content, doc_id


def main():
    md_files = list(VAULT_ROOT.rglob('*.md'))
    updated = 0
    skipped = 0

    for fp in md_files:
        rel = fp.relative_to(VAULT_ROOT)
        if str(rel) == 'CLAUDE.md' or '.claude' in fp.parts:
            skipped += 1
            continue

        content = fp.read_text(encoding='utf-8')
        if has_doc_id(content):
            skipped += 1
            continue

        new_content, doc_id = add_doc_id(content)
        fp.write_text(new_content, encoding='utf-8')
        print(f'[+] {rel} -> {doc_id}')
        updated += 1

    print(f'\nDone: {updated} updated, {skipped} skipped.')


if __name__ == '__main__':
    main()
