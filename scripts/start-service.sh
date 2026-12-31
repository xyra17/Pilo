#!/bin/zsh
set -eu
umask 077
cd "${0:A:h:h}"
source scripts/environment.sh
if pilo_healthy; then
    [[ "${1:-}" = '--browser' ]] && open "$pilo_url/"
    exit 0
fi
if ! pilo_port_free; then
    print -u2 "端口 $PILO_PORT 已有其他应用占用。请先退出旧版 Pilo，或为 PILO_PORT 指定另一个端口。"
    exit 3
fi
if [[ ! -x .venv/bin/python || uv.lock -nt .venv/.pilo-runtime || pyproject.toml -nt .venv/.pilo-runtime ]]; then
    if ! command -v uv >/dev/null; then
        print -u2 '需要 uv 来准备本机运行环境。请安装 uv 后重新打开。'
        exit 4
    fi
    uv sync --frozen --no-dev --inexact
    touch .venv/.pilo-runtime
fi
if [[ ! -s web/dist/index.html || web/package-lock.json -nt web/dist/index.html || web/index.html -nt web/dist/index.html || web/vite.config.ts -nt web/dist/index.html ]] || [[ -n "$(find web/src web/public -newer web/dist/index.html -print -quit)" ]]; then
    if ! command -v npm >/dev/null; then
        print -u2 '首次构建界面需要 Node.js 20 或更高版本和 npm。'
        exit 4
    fi
    (
        cd web
        if [[ ! -x node_modules/.bin/vite || package-lock.json -nt node_modules/.package-lock.json ]]; then
            npm ci --no-audit --no-fund
        fi
        npm run build
    )
fi
if [[ "$(uname)" = Darwin ]]; then
    zsh scripts/build-mac.sh --helpers || print -u2 '本次跳过 Mac 扩展。安装 Xcode 命令行工具后可重试。'
    if ! /usr/bin/curl --noproxy '*' -fsS --max-time 1 http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
        open -g -a Ollama 2>/dev/null || print -u2 '需要本机模型时，请启动 Ollama。'
    fi
fi
if [[ "${1:-}" = '--browser' ]]; then
    (
        for i in {1..180}; do
            if pilo_healthy; then
                open "$pilo_url/"
                exit 0
            fi
            sleep 0.25
        done
    ) &
fi
exec .venv/bin/python -m pilo
