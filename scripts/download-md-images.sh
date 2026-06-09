#!/bin/bash
# 下载 Markdown 文件中的 CDN 图片到本地 img 目录
# 用法: ./scripts/download-md-images.sh <markdown文件路径>

set -e

MD_FILE="$1"
if [ -z "$MD_FILE" ]; then
    echo "用法: $0 <markdown文件路径>"
    echo "示例: $0 待归档/分布式策略.md"
    exit 1
fi

# 获取仓库根目录
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IMG_DIR="$REPO_ROOT/img"

mkdir -p "$IMG_DIR"

echo "正在处理: $MD_FILE"

# 提取 CDN 链接并下载
grep -oE 'https://cdn\.nlark\.com[^)]+' "$MD_FILE" | while read -r url; do
    # 从 URL 提取文件名
    filename=$(basename "$url" | cut -d'?' -f1)

    # 如果文件名太乱，使用 md5 命名
    if [ ${#filename} -gt 50 ]; then
        filename="cdn_$(echo "$url" | md5 | cut -c1-8).png"
    fi

    echo "下载: $url -> $filename"
    curl -sL "$url" -o "$IMG_DIR/$filename"

    # 替换文档中的链接
    sed -i '' "s|$url|/img/$filename|g" "$MD_FILE"
done

echo "完成！图片已保存到 $IMG_DIR"
echo "CDN 链接已替换为本地路径"
