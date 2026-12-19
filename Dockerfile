# Wan 2.2 image-to-video worker for Runpod serverless, pinned.
#
# Fork of wlsdml1114/generate_video (commit 4b6d5ec, 2026-01-26). Changes:
#   - every source is pinned: the base image by digest, ComfyUI and each custom
#     node by commit, every model file by Hugging Face revision and checked
#     against its SHA-256. The commits are the last ones before 2026-01-26,
#     the state the upstream author last built and tested.
#   - only the three node packs the workflows use are installed (KJNodes,
#     VideoHelperSuite, WanVideoWrapper). Dropped: ComfyUI-Manager,
#     ComfyUI-GGUF, ComfyUI-GGUF-FantasyTalking, ComfyUI-wanBlockswap and the
#     three eddyhhlure1Eddy repos. The one node used from those
#     (WanVideoEnhancedBlockSwap, with 0 blocks swapped) is replaced in the
#     workflows by WanVideoWrapper's own WanVideoBlockSwap.
#
# Still not pinned: Python packages from each requirements.txt are resolved
# when the image is built. The base image's own build source is not published.

# wlsdml1114/engui_genai-base_blackwell:1.1 as of 2026-01-26
FROM wlsdml1114/engui_genai-base_blackwell@sha256:2b9a3c212c4b58a2490801458d84136004de232d612ecf38df00f66ad7734d74 AS runtime

ARG COMFYUI_COMMIT=7ee77ff038937bdfdbea5d603ad8d4c487c14fd6
ARG KJNODES_COMMIT=124430cade3300b8061c680e9923733eead34dd1
ARG VHS_COMMIT=993082e4f2473bf4acaf06f51e33877a7eb38960
ARG WANVIDEO_COMMIT=2952f5d9dd842abe548f2460ec95e6a3488c332f

RUN pip install -U "huggingface_hub[hf_transfer]"
RUN pip install runpod websocket-client

WORKDIR /

# Clones one repository at one exact commit.
RUN printf '%s\n' '#!/bin/sh' 'set -e' \
        'git init -q "$1" && cd "$1"' \
        'git fetch -q --depth 1 "$2" "$3"' \
        'git checkout -q FETCH_HEAD' \
        'test "$(git rev-parse HEAD)" = "$3"' \
        > /usr/local/bin/clone-at && chmod +x /usr/local/bin/clone-at

RUN clone-at /ComfyUI https://github.com/comfyanonymous/ComfyUI.git "$COMFYUI_COMMIT" && \
    cd /ComfyUI && pip install -r requirements.txt

RUN clone-at /ComfyUI/custom_nodes/ComfyUI-KJNodes https://github.com/kijai/ComfyUI-KJNodes "$KJNODES_COMMIT" && \
    pip install -r /ComfyUI/custom_nodes/ComfyUI-KJNodes/requirements.txt

RUN clone-at /ComfyUI/custom_nodes/ComfyUI-VideoHelperSuite https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite "$VHS_COMMIT" && \
    pip install -r /ComfyUI/custom_nodes/ComfyUI-VideoHelperSuite/requirements.txt

RUN clone-at /ComfyUI/custom_nodes/ComfyUI-WanVideoWrapper https://github.com/kijai/ComfyUI-WanVideoWrapper "$WANVIDEO_COMMIT" && \
    pip install -r /ComfyUI/custom_nodes/ComfyUI-WanVideoWrapper/requirements.txt

# Downloads one model file at a fixed revision and checks its SHA-256.
RUN printf '%s\n' '#!/bin/sh' 'set -e' \
        'wget -q "https://huggingface.co/$1/resolve/$2/$3" -O "$5"' \
        'echo "$4  $5" | sha256sum -c -' \
        > /usr/local/bin/fetch-model && chmod +x /usr/local/bin/fetch-model

RUN fetch-model Kijai/WanVideo_comfy_fp8_scaled ee5139084ab88f9705d781addc69091813c9f797 \
        I2V/Wan2_2-I2V-A14B-HIGH_fp8_e4m3fn_scaled_KJ.safetensors \
        b3a6e732feb5fd5fa35f5e3ef612fa1f0a77dc66601fbf999d4f84a01e7120a6 \
        /ComfyUI/models/diffusion_models/Wan2_2-I2V-A14B-HIGH_fp8_e4m3fn_scaled_KJ.safetensors
RUN fetch-model Kijai/WanVideo_comfy_fp8_scaled ee5139084ab88f9705d781addc69091813c9f797 \
        I2V/Wan2_2-I2V-A14B-LOW_fp8_e4m3fn_scaled_KJ.safetensors \
        3338c9e672ad9e406a28b38231d6c9d94bf63ab73c3940b91428321993491bb8 \
        /ComfyUI/models/diffusion_models/Wan2_2-I2V-A14B-LOW_fp8_e4m3fn_scaled_KJ.safetensors

RUN fetch-model lightx2v/Wan2.2-Lightning 18bccf8884ec0a078eed79785eb4ef13ea16ce1e \
        Wan2.2-I2V-A14B-4steps-lora-rank64-Seko-V1/high_noise_model.safetensors \
        d176c808d6fc461999b68e321efcb7501b20b8c3797523ed0df14f7d1deff11e \
        /ComfyUI/models/loras/high_noise_model.safetensors
RUN fetch-model lightx2v/Wan2.2-Lightning 18bccf8884ec0a078eed79785eb4ef13ea16ce1e \
        Wan2.2-I2V-A14B-4steps-lora-rank64-Seko-V1/low_noise_model.safetensors \
        024f21de095bc8fad9809ded3e9e49a2e170dcf27075da8145ba7d60d8aab7f9 \
        /ComfyUI/models/loras/low_noise_model.safetensors

# Comfy-Org/Wan_2.1_ComfyUI_repackaged now redirects to Comfy-Org/Wan-2.1.
RUN fetch-model Comfy-Org/Wan-2.1 4b14eda4220892a011ce1b8e7cd360c9c635ddba \
        split_files/clip_vision/clip_vision_h.safetensors \
        64a7ef761bfccbadbaa3da77366aac4185a6c58fa5de5f589b42a65bcc21f161 \
        /ComfyUI/models/clip_vision/clip_vision_h.safetensors
RUN fetch-model Kijai/WanVideo_comfy db970e796849e821666934363910fc34a43c232a \
        umt5-xxl-enc-bf16.safetensors \
        4fa971faf306cad919033d5bbe192e571dc08452f800cbf2ec3c73977c01b2cc \
        /ComfyUI/models/text_encoders/umt5-xxl-enc-bf16.safetensors
RUN fetch-model Kijai/WanVideo_comfy db970e796849e821666934363910fc34a43c232a \
        Wan2_1_VAE_bf16.safetensors \
        1ab9a32cc2c740f6e39d80d367ce5dcc28db8c71b79b28670546b8973e9d75f9 \
        /ComfyUI/models/vae/Wan2_1_VAE_bf16.safetensors

# Extra LoRAs, pinned by SHA-256 (see loras.txt).
COPY loras.txt /loras.txt
RUN grep -v '^[[:space:]]*\(#\|$\)' /loras.txt | while read -r url sum name; do \
        case "$name" in */*|..*|"") echo "bad LoRA file name: $name"; exit 1 ;; esac; \
        wget -q "$url" -O "/ComfyUI/models/loras/$name" && \
        echo "$sum  /ComfyUI/models/loras/$name" | sha256sum -c - || exit 1; \
    done

COPY . .
COPY extra_model_paths.yaml /ComfyUI/extra_model_paths.yaml
RUN chmod +x /entrypoint.sh

CMD ["/entrypoint.sh"]
