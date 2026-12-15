#!/usr/bin/env bash
# Build the AgentCore Runtime deployment package (ARM64, Python 3.13).
# The package folder holds the runtime dependencies + the travel_agent.py entrypoint;
# CDK zips it at deploy time.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AGENT_DIR="$SCRIPT_DIR/agent_files"
BUILD_DIR="$AGENT_DIR/deployment_package"

echo "→ Cleaning previous build"
rm -rf "$BUILD_DIR" "$AGENT_DIR/deployment_package.zip"
mkdir -p "$BUILD_DIR"

echo "→ Installing dependencies for ARM64 / Python 3.13"
uv pip install \
  --python-platform aarch64-manylinux2014 \
  --python-version 3.13 \
  --target="$BUILD_DIR" \
  --only-binary=:all: \
  -r "$AGENT_DIR/requirements.txt"

echo "→ Copying agent source"
cp "$AGENT_DIR/travel_agent.py" "$BUILD_DIR/"
echo "→ Done: $BUILD_DIR"
