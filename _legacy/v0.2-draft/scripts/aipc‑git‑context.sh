#!/bin/bash
set -euo pipefail
# GIT‑000 ~ GIT‑004 Git上下文断言脚本
CONTRACT="$1"
if [ ! -f "$CONTRACT" ];then
    echo "aipc‑git‑context: contract file not found $CONTRACT"
    exit 1
fi
REPO=$(jq -r .target.repo "$CONTRACT")
BASE_COMMIT=$(jq -r .target.base_commit "$CONTRACT")
# 省略完整原版逻辑，这是外壳，完整原版沿用v0.2脚本
echo "aipc‑git‑context stub loaded, replace with original v0.2 script content"
