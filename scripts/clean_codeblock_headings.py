#!/usr/bin/env python3
import re
import sys
from pathlib import Path


def strip_existing_number(content: str) -> str:
    """移除已有的标题编号"""
    patterns = [
        r'^[一二三四五六七八九十]+、\s*',
        r'^\d+(?:\.\d+)*\.\s*',
        r'^\d+(?:\.\d+)+(?=\s|\S)',
        r'^\d+(?=\s)',
        r'^\(\d+(?:\.\d+)*\)\s*',
    ]
    for pattern in patterns:
        content = re.sub(pattern, '', content)
    return content.strip()


def clean_code_blocks(file_path: Path) -> None:
    content = file_path.read_text(encoding='utf-8')
    lines = content.split('\n')
    result_lines = []
    in_code_block = False
    changes = []

    for line_num, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith('```'):
            in_code_block = not in_code_block
            result_lines.append(line)
            continue

        if in_code_block:
            # 在代码块内，如果是标题行，去掉已有编号
            match = re.match(r'^(#{1,6})\s+(.+)$', line)
            if match:
                hashes = match.group(1)
                content = match.group(2)
                clean_content = strip_existing_number(content)
                new_line = f"{hashes} {clean_content}"
                if line != new_line:
                    changes.append((line_num, line, new_line))
                result_lines.append(new_line)
            else:
                result_lines.append(line)
        else:
            result_lines.append(line)

    file_path.write_text('\n'.join(result_lines), encoding='utf-8')
    print(f"✓ {file_path.name} 已清理代码块内 {len(changes)} 处标题编号")
    for line_num, old, new in changes:
        print(f"  行 {line_num}: {old} → {new}")


if __name__ == '__main__':
    clean_code_blocks(Path(sys.argv[1]))
