#!/usr/bin/env python3
"""
Markdown 标题自动编号工具

编号规则：
- 一级标题：1, 2, 3...
- 二级标题：1.1, 1.2, 2.1...
- 三级标题：1.1.1, 1.1.2...
- 四级及以下：(1), (2), (3)...

使用方法：
  python renumber_headings.py <file.md>           # 处理单个文件
  python renumber_headings.py <file.md> --dry-run # 预览不修改
"""

import re
import sys
from pathlib import Path


def parse_heading(line: str) -> tuple[int, str] | None:
    """解析标题行，返回 (级别, 标题内容) 或 None"""
    match = re.match(r'^(#{1,6})\s+(.+)$', line)
    if match:
        level = len(match.group(1))
        content = match.group(2)
        return level, content
    return None


def strip_existing_number(content: str) -> str:
    """移除已有的标题编号"""
    # 匹配格式：
    patterns = [
        # 中文编号：一、二、三、十、等
        r'^[一二三四五六七八九十]+、\s*',
        # 数字点分格式（带结尾点）：1. 或 1.1. 或 1.1.1.
        r'^\d+(?:\.\d+)*\.\s*',
        # 数字点分格式（不带结尾点，后面是空格或中文）：1.1 或 2.1
        r'^\d+(?:\.\d+)+(?=\s|\S)',
        # 单个编号后空格：1 标题 / 12 标题
        # 限制为 1-2 位，避免误删 "350 万 DAU" 这类以业务数字开头的标题。
        r'^\d{1,2}(?=\s)',
        # 括号格式：(1) 或 (1.1)
        r'^\(\d+(?:\.\d+)*\)\s*',
    ]
    for pattern in patterns:
        new_content = re.sub(pattern, '', content)
        if new_content != content:
            return new_content.strip()
    return content.strip()


def generate_number(counters: list[int], level: int) -> str:
    """根据计数器生成标题编号"""
    if level <= 3:
        # 前三级用点分格式：1, 1.1, 1.1.1
        return '.'.join(str(counters[i]) for i in range(level)) + '.'
    else:
        # 四级及以下用括号格式：(1), (2), (3)
        return f'({counters[level - 1]})'


def renumber_file(file_path: Path, dry_run: bool = False) -> None:
    """重新编号文件的标题"""
    content = file_path.read_text(encoding='utf-8')
    lines = content.split('\n')

    counters = [0, 0, 0, 0, 0, 0]  # 支持六级标题
    result_lines = []
    changes = []
    in_code_block = False

    for line_num, line in enumerate(lines, 1):
        # 检测代码块边界（ fenced code block ）
        stripped = line.strip()
        if stripped.startswith('```'):
            in_code_block = not in_code_block
            result_lines.append(line)
            continue

        if in_code_block:
            result_lines.append(line)
            continue

        parsed = parse_heading(line)
        if parsed:
            level, content = parsed
            # 移除旧编号
            clean_content = strip_existing_number(content)
            # 更新计数器
            counters[level - 1] += 1
            # 下级标题重置
            for i in range(level, 6):
                counters[i] = 0
            # 生成新编号
            number = generate_number(counters, level)
            new_content = f"{number} {clean_content}"
            new_line = f"{'#' * level} {new_content}"

            if line != new_line:
                changes.append((line_num, line, new_line))
            result_lines.append(new_line)
        else:
            result_lines.append(line)

    if not changes:
        print(f"✓ {file_path.name} 无需修改")
        return

    if dry_run:
        print(f"📝 {file_path.name} 预览修改 (共 {len(changes)} 处):\n")
        for line_num, old, new in changes[:10]:  # 最多显示10处
            print(f"  行 {line_num}:")
            print(f"    - {old}")
            print(f"    + {new}")
        if len(changes) > 10:
            print(f"  ... 还有 {len(changes) - 10} 处修改")
    else:
        file_path.write_text('\n'.join(result_lines), encoding='utf-8')
        print(f"✓ {file_path.name} 已更新 {len(changes)} 处标题")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    file_path = Path(sys.argv[1])
    dry_run = '--dry-run' in sys.argv

    if not file_path.exists():
        print(f"错误: 文件不存在 - {file_path}")
        sys.exit(1)

    renumber_file(file_path, dry_run)


if __name__ == '__main__':
    main()
