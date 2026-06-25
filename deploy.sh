#!/bin/bash
set -euo pipefail

# Build from the directory this script lives in (the synced project root),
# so `docker build .` always uses the correct context regardless of caller cwd.
cd "$(dirname "$(readlink -f "$0")")"

# --- CONFIGURATION ---
REGISTRY="10.240.200.46:5000"
IMAGE_NAME="transcontract_api"
NAMESPACE="rpa-test-test"
DEPLOYMENT="transcontract-api"
# Generates a tag like: 20231027-093015 (YearMonthDay-HourMinSec)
TAG=$(date +%Y%m%d-%H%M%S)
FULL_IMAGE="$REGISTRY/$IMAGE_NAME:$TAG"

echo "============================================"
echo "🚀 Starting Deployment for tag: $TAG"
echo "============================================"

# 1. Build the image
echo "🛠  Building Docker image..."
DOCKER_BUILDKIT=0 docker build -t $FULL_IMAGE . || { echo "❌ Build failed"; exit 1; }

# 2. Push to Local Registry
echo "wu  Pushing to Registry ($REGISTRY)..."
docker push $FULL_IMAGE || { echo "❌ Push failed"; exit 1; }

# 3. Update Kubernetes
echo "☸️  Updating Kubernetes Deployment..."
kubectl set image deployment/$DEPLOYMENT \
  $DEPLOYMENT=$FULL_IMAGE \
  -n $NAMESPACE

echo "============================================"
echo "✅ SUCCESS! Deployed version: $TAG"
echo "============================================"
