# zsh. Finder and Dock launches do not read an interactive user's shell profile.
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:${PATH:-/usr/bin:/bin:/usr/sbin:/sbin}"
if ! command -v node >/dev/null || ! command -v npm >/dev/null || ! node -e 'process.exit(+process.versions.node.split(".")[0] < 20 ? 1 : 0)'; then
    for bin in "$HOME"/.nvm/versions/node/v*/bin(NOn); do
        if [[ -x "$bin/npm" ]] && "$bin/node" -e 'process.exit(+process.versions.node.split(".")[0] < 20 ? 1 : 0)'; then
            export PATH="$bin:$PATH"
            break
        fi
    done
fi
export PILO_PORT="${PILO_PORT:-8765}"
if [[ "$PILO_PORT" != <1024-65535> ]]; then
    print -u2 'PILO_PORT 应为 1024 到 65535 之间的端口。'
    exit 2
fi
pilo_url="http://127.0.0.1:$PILO_PORT"
pilo_healthy() {
    /usr/bin/curl --noproxy '*' --connect-timeout 1 --max-time 2 -fsS "$pilo_url/api/health" 2>/dev/null | /usr/bin/grep -Fq '"app":"pilo.personal","version":"2.3","ui":true'
}
pilo_port_free() {
    ! /usr/bin/nc -z -G 1 127.0.0.1 "$PILO_PORT" 2>/dev/null
}
