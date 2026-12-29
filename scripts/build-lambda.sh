#!/usr/bin/env bash
# Lambda に載せるフォルダー(backend/.lambda_package)を作る。
set -euo pipefail
cd "$(dirname "$0")/../backend"
rm -rf .lambda_package
python3 -m pip install --quiet --disable-pip-version-check -r requirements.txt -t .lambda_package \
  --platform manylinux2014_aarch64 --platform manylinux_2_28_aarch64 \
  --implementation cp --python-version 3.12 --only-binary=:all:
cp -r app .lambda_package/app
find .lambda_package -name __pycache__ -type d -prune -exec rm -rf {} +
echo "backend/.lambda_package を作りました"
