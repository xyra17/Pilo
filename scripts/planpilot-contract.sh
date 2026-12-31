#!/bin/zsh
# Runs Pilo's integration cases under the other project's own in-memory fixtures.
set -eu
umask 077
root=${0:A:h:h}
source_dir=${1:-"$HOME/Desktop/PlanPilot/backend"}
source_dir=${source_dir:A}
python=${PLANPILOT_TEST_PYTHON:-"$source_dir/.venv/bin/python"}
if [[ ! -x "$python" || ! -f "$source_dir/tests/conftest.py" ]]; then
    print -u2 '请将 PlanPilot 的 backend 目录作为第一个参数，并准备好它的测试虚拟环境。'
    exit 2
fi
if ! grep -Fq 'sqlite+aiosqlite:///:memory:' "$source_dir/tests/conftest.py" ||
   ! grep -Fq '_db.engine = _TEST_ENGINE' "$source_dir/tests/conftest.py"; then
    print -u2 '此版本的 PlanPilot 未使用已验证的内存数据库夹具，请先检查它的测试配置。'
    exit 2
fi
temp=$(mktemp -d "${TMPDIR:-/tmp}/pilo-planpilot.XXXXXXXX")
trap 'rm -rf -- "$temp"' EXIT
mkdir -p "$temp/backend/tests" "$temp/home"
# Never copy a working database, user uploads, repository metadata or .env files.
rsync -r --exclude='__pycache__' --exclude='*.db*' --exclude='*.sqlite*' --exclude='.env*' \
    "$source_dir/src" "$source_dir/pyproject.toml" "$source_dir/pytest.ini" "$temp/backend/"
cp "$source_dir/tests/conftest.py" "$root/evaluation/planpilot_contract.py" "$temp/backend/tests/"
cd "$temp/backend"
env -i HOME="$temp/home" PATH="$PATH" PYTHONPATH="$root" TMPDIR="$temp" \
    SECRET_KEY="$("$python" -I -B -c 'import secrets; print(secrets.token_hex(32))')" \
    REDIS_URL=redis://127.0.0.1:1/0 \
    "$python" -B -m pytest -p no:cacheprovider --tb=short -q tests/planpilot_contract.py
