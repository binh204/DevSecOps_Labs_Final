#!/bin/bash
echo ""
echo "========== DEPLOY TO TARGET SERVER (VM1) =========="

# Kiểm tra các biến môi trường từ GitHub Actions
if [ -z "$GITHUB_TOKEN" ] || [ -z "$IMAGE_TAG" ]; then
    echo "ERROR: GITHUB_TOKEN or IMAGE_TAG is not set!" >&2
    exit 1
fi

TARGET_IP="192.168.11.129"
TARGET_USER="target_server"
CONTAINER_NAME="${CONTAINER_NAME:-juice-shop}"
HOST_PORT="${HOST_PORT:-3000}"
RESTART_POLICY="${RESTART_POLICY:-always}"
IMAGE_NAME="ghcr.io/binh204/juice-shop:$IMAGE_TAG"

echo "Deploying image: $IMAGE_NAME to $TARGET_USER@$TARGET_IP (container: $CONTAINER_NAME, port: $HOST_PORT)..."

# Options SSH dùng chung
SSH_CMD="ssh -o StrictHostKeyChecking=no -o ConnectTimeout=10 $TARGET_USER@$TARGET_IP"

# 1. Đăng nhập vào GHCR trên Target Server
echo "1. Logging in to GHCR on Target Server..."
$SSH_CMD "echo '$GITHUB_TOKEN' | docker login ghcr.io -u $GITHUB_ACTOR --password-stdin"
if [ $? -ne 0 ]; then
    echo "ERROR: Failed to login to GHCR on target server!" >&2
    exit 1
fi

# 2. Máy Target tự kéo (pull) Image trực tiếp từ GHCR
echo "2. Pulling image $IMAGE_NAME from GHCR on Target Server..."
$SSH_CMD "docker pull $IMAGE_NAME"
if [ $? -ne 0 ]; then
    echo "ERROR: Failed to pull image $IMAGE_NAME from GHCR!" >&2
    exit 1
fi

# 3. Xóa container cũ (dùng rm -f trực tiếp)
echo "3. Removing old $CONTAINER_NAME container..."
$SSH_CMD "docker rm -f $CONTAINER_NAME 2>/dev/null || true"

# 4. Khởi chạy container mới từ Image vừa pull về từ GHCR
echo "4. Starting new $CONTAINER_NAME container on port $HOST_PORT..."
$SSH_CMD "docker run -d --name $CONTAINER_NAME --log-driver syslog --log-opt tag=$CONTAINER_NAME -e NODE_ENV=unsafe -p $HOST_PORT:3000 --restart $RESTART_POLICY $IMAGE_NAME"
if [ $? -ne 0 ]; then
    echo "ERROR: Docker run on target server failed!" >&2
    exit 1
fi

# 5. Dọn dẹp các dangling layer cũ trên Target Server
echo "5. Cleaning up old dangling images on target server..."
$SSH_CMD "docker image prune -f 2>/dev/null || true"

echo "Deploy completed successfully to target server."