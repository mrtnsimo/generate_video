#!/bin/bash

# Exit immediately if a command exits with a non-zero status.
set -e

# Start ComfyUI in the background, reachable only from inside this container
# (the handler talks to it on 127.0.0.1).
# SageAttention in the base image is built for Blackwell GPUs only
# (TORCH_CUDA_ARCH_LIST=12.0), so it is used only when ATTENTION_MODE=sageattn
# is set on the endpoint (with a Blackwell GPU). Otherwise PyTorch's own
# attention (sdpa) is used, which runs on any GPU.
echo "Starting ComfyUI in the background..."
if [ "${ATTENTION_MODE:-sdpa}" = "sageattn" ]; then
    python /ComfyUI/main.py --listen 127.0.0.1 --use-sage-attention &
else
    python /ComfyUI/main.py --listen 127.0.0.1 &
fi

# Wait for ComfyUI to be ready
echo "Waiting for ComfyUI to be ready..."
max_wait=120  # 최대 2분 대기
wait_count=0
while [ $wait_count -lt $max_wait ]; do
    if curl -s http://127.0.0.1:8188/ > /dev/null 2>&1; then
        echo "ComfyUI is ready!"
        break
    fi
    echo "Waiting for ComfyUI... ($wait_count/$max_wait)"
    sleep 2
    wait_count=$((wait_count + 2))
done

if [ $wait_count -ge $max_wait ]; then
    echo "Error: ComfyUI failed to start within $max_wait seconds"
    exit 1
fi

# Start the handler in the foreground
# 이 스크립트가 컨테이너의 메인 프로세스가 됩니다.
echo "Starting the handler..."
exec python handler.py