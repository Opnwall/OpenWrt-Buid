#!/usr/bin/env bash
# 只保留最近 3 次编译成果（Release、Actions Artifacts、构建缓存）。
# 固定缓存 Release（toolchain-cache / staging-cache）不参与清理。
# 用法：bash scripts/prune-releases.sh [保留次数，默认 3]
set -euo pipefail

KEEP="${1:-3}"
: "${GITHUB_REPOSITORY:?需要在 GitHub Actions 中运行}"
: "${GH_TOKEN:?需要 GH_TOKEN}"

echo "===== 清理策略：仅保留最近 ${KEEP} 次编译成果 ====="

# 1) Release（排除工具链缓存专用 tag）
echo "--- Release ---"
gh api --paginate "repos/${GITHUB_REPOSITORY}/releases?per_page=100" \
  | jq -r '.[]? | select(.draft == false)
           | select(.tag_name != "toolchain-cache" and .tag_name != "staging-cache")
           | [.created_at, (.id|tostring), .tag_name] | @tsv' \
  | sort -r | tail -n +"$((KEEP + 1))" \
  | while IFS=$'\t' read -r created id tag; do
        [ -z "$tag" ] && continue
        echo "删除旧 Release: $tag ($created)"
        gh release delete "$tag" -y 2>/dev/null || \
            gh api -X DELETE "repos/${GITHUB_REPOSITORY}/releases/${id}" >/dev/null 2>&1 || true
        gh api -X DELETE "repos/${GITHUB_REPOSITORY}/git/refs/tags/${tag}" >/dev/null 2>&1 || true
    done

# 2) Actions Artifacts（固件与诊断各保留最近 KEEP 份）
echo "--- Actions Artifacts ---"
for prefix in ponwrt-an7581- diag-; do
    gh api --paginate "repos/${GITHUB_REPOSITORY}/actions/artifacts?per_page=100" \
      | jq -r --arg p "$prefix" '.artifacts[]?
           | select(.name | startswith($p))
           | select(.expired == false)
           | [.created_at, (.id|tostring), .name] | @tsv' \
      | sort -r | tail -n +"$((KEEP + 1))" \
      | while IFS=$'\t' read -r created id name; do
            [ -z "$id" ] && continue
            echo "删除旧 Artifact: $name ($created)"
            gh api -X DELETE "repos/${GITHUB_REPOSITORY}/actions/artifacts/${id}" >/dev/null 2>&1 || true
        done
done

# 3) Actions Caches（每类缓存只保留最新 1 份，避免占满 10GB 配额）
echo "--- Actions Caches ---"
for prefix in toolchain- dl- cc-; do
    gh api --paginate "repos/${GITHUB_REPOSITORY}/actions/caches?per_page=100" \
      | jq -r --arg p "$prefix" '.actions_caches[]?
           | select(.key | startswith($p))
           | [.last_accessed_at, (.id|tostring), .key] | @tsv' \
      | sort -r | tail -n +2 \
      | while IFS=$'\t' read -r accessed id key; do
            [ -z "$id" ] && continue
            echo "删除旧 Cache: $key ($accessed)"
            gh api -X DELETE "repos/${GITHUB_REPOSITORY}/actions/caches/${id}" >/dev/null 2>&1 || true
        done
done

# 4) 工作流运行记录（保留最近 KEEP 次，连同其日志/产物）
echo "--- Workflow Runs ---"
# 用 workflow ID 查询，避免 GITHUB_WORKFLOW_REF 在 tag/branch 触发下格式变化导致 404
wf_id=$(gh api "repos/${GITHUB_REPOSITORY}/actions/workflows" 2>/dev/null \
  | jq -r '.workflows[]? | select(.path == ".github/workflows/build.yml") | .id' \
  | head -n 1 || true)
if [ -n "$wf_id" ]; then
    (gh api --paginate "repos/${GITHUB_REPOSITORY}/actions/workflows/${wf_id}/runs?per_page=100" 2>/dev/null || true) \
      | jq -r '.workflow_runs[]? | [.created_at, (.id|tostring), .display_title] | @tsv' \
      | sort -r | tail -n +"$((KEEP + 1))" \
      | while IFS=$'\t' read -r created id title; do
            [ -z "$id" ] && continue
            echo "删除旧 Workflow Run: $title ($created)"
            gh api -X DELETE "repos/${GITHUB_REPOSITORY}/actions/runs/${id}" >/dev/null 2>&1 || true
        done
else
    echo "::warning::未能定位 workflow ID，跳过 Workflow Runs 清理"
fi

echo "===== 清理完成 ====="
gh release list --limit 10 || true
