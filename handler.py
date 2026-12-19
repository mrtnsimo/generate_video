import runpod
import os
import websocket
import base64
import json
import uuid
import logging
import urllib.request
import urllib.parse
import urllib.error
import binascii # Base64 에러 처리를 위해 import
import subprocess
import shutil
import time
# 로깅 설정
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


server_address = os.getenv('SERVER_ADDRESS', '127.0.0.1')
# 'sdpa' (any GPU) unless the endpoint sets ATTENTION_MODE=sageattn (Blackwell only).
attention_mode = os.getenv('ATTENTION_MODE', 'sdpa')
client_id = str(uuid.uuid4())
def to_nearest_multiple_of_16(value):
    """주어진 값을 가장 가까운 16의 배수로 보정, 최소 16 보장"""
    try:
        numeric_value = float(value)
    except Exception:
        raise Exception(f"width/height 값이 숫자가 아닙니다: {value}")
    adjusted = int(round(numeric_value / 16.0) * 16)
    if adjusted < 16:
        adjusted = 16
    return adjusted
def process_input(input_data, temp_dir, output_filename, input_type):
    """입력 데이터를 처리하여 파일 경로를 반환하는 함수"""
    if input_type == "path":
        # 경로인 경우 그대로 반환
        logger.info(f"📁 경로 입력 처리: {input_data}")
        return input_data
    elif input_type == "url":
        # URL인 경우 다운로드
        logger.info(f"🌐 URL 입력 처리: {input_data}")
        os.makedirs(temp_dir, exist_ok=True)
        file_path = os.path.abspath(os.path.join(temp_dir, output_filename))
        return download_file_from_url(input_data, file_path)
    elif input_type == "base64":
        # Base64인 경우 디코딩하여 저장
        logger.info(f"🔢 Base64 입력 처리")
        return save_base64_to_file(input_data, temp_dir, output_filename)
    else:
        raise Exception(f"지원하지 않는 입력 타입: {input_type}")

        
def download_file_from_url(url, output_path):
    """URL에서 파일을 다운로드하는 함수"""
    try:
        # wget을 사용하여 파일 다운로드
        result = subprocess.run([
            'wget', '-O', output_path, '--no-verbose', url
        ], capture_output=True, text=True)
        
        if result.returncode == 0:
            logger.info(f"✅ URL에서 파일을 성공적으로 다운로드했습니다: {url} -> {output_path}")
            return output_path
        else:
            logger.error(f"❌ wget 다운로드 실패: {result.stderr}")
            raise Exception(f"URL 다운로드 실패: {result.stderr}")
    except subprocess.TimeoutExpired:
        logger.error("❌ 다운로드 시간 초과")
        raise Exception("다운로드 시간 초과")
    except Exception as e:
        logger.error(f"❌ 다운로드 중 오류 발생: {e}")
        raise Exception(f"다운로드 중 오류 발생: {e}")


def save_base64_to_file(base64_data, temp_dir, output_filename):
    """Base64 데이터를 파일로 저장하는 함수"""
    try:
        # Base64 문자열 디코딩
        decoded_data = base64.b64decode(base64_data)
        
        # 디렉토리가 존재하지 않으면 생성
        os.makedirs(temp_dir, exist_ok=True)
        
        # 파일로 저장
        file_path = os.path.abspath(os.path.join(temp_dir, output_filename))
        with open(file_path, 'wb') as f:
            f.write(decoded_data)
        
        logger.info(f"✅ Base64 입력을 '{file_path}' 파일로 저장했습니다.")
        return file_path
    except (binascii.Error, ValueError) as e:
        logger.error(f"❌ Base64 디코딩 실패: {e}")
        raise Exception(f"Base64 디코딩 실패: {e}")
    
def queue_prompt(prompt):
    url = f"http://{server_address}:8188/prompt"
    logger.info(f"Queueing prompt to: {url}")
    p = {"prompt": prompt, "client_id": client_id}
    data = json.dumps(p).encode('utf-8')
    req = urllib.request.Request(url, data=data)
    return json.loads(urllib.request.urlopen(req).read())

def get_image(filename, subfolder, folder_type):
    url = f"http://{server_address}:8188/view"
    logger.info(f"Getting image from: {url}")
    data = {"filename": filename, "subfolder": subfolder, "type": folder_type}
    url_values = urllib.parse.urlencode(data)
    with urllib.request.urlopen(f"{url}?{url_values}") as response:
        return response.read()

def get_history(prompt_id):
    url = f"http://{server_address}:8188/history/{prompt_id}"
    logger.info(f"Getting history from: {url}")
    with urllib.request.urlopen(url) as response:
        return json.loads(response.read())

def get_videos(ws, prompt):
    prompt_id = queue_prompt(prompt)['prompt_id']
    output_videos = {}
    while True:
        out = ws.recv()
        if isinstance(out, str):
            message = json.loads(out)
            if message['type'] == 'executing':
                data = message['data']
                if data['node'] is None and data['prompt_id'] == prompt_id:
                    break
        else:
            continue

    history = get_history(prompt_id)[prompt_id]
    for node_id in history['outputs']:
        node_output = history['outputs'][node_id]
        videos_output = []
        if 'gifs' in node_output:
            for video in node_output['gifs']:
                # fullpath를 이용하여 직접 파일을 읽고 base64로 인코딩
                with open(video['fullpath'], 'rb') as f:
                    video_data = base64.b64encode(f.read()).decode('utf-8')
                videos_output.append(video_data)
                # The clip is returned in the response; keep no copy on the worker.
                remove_quietly(video['fullpath'])
                remove_quietly(os.path.splitext(video['fullpath'])[0] + '.png')
        output_videos[node_id] = videos_output

    forget_history(prompt_id)
    return output_videos

def remove_quietly(path):
    try:
        os.remove(path)
    except OSError:
        pass

def forget_history(prompt_id):
    """Drops this prompt (which holds the text prompt) from ComfyUI's in-memory history."""
    try:
        data = json.dumps({"delete": [prompt_id]}).encode('utf-8')
        urllib.request.urlopen(urllib.request.Request(f"http://{server_address}:8188/history", data=data), timeout=10)
    except Exception as e:
        logger.warning(f"Could not clear ComfyUI history: {e}")

LORA_DIR = "/ComfyUI/models/loras"
LORA_LIST = "/loras.txt"

def lora_list():
    """{file name: (url, sha256)} from loras.txt."""
    entries = {}
    try:
        with open(LORA_LIST, encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) == 3 and not parts[0].startswith("#"):
                    url, digest, name = parts
                    entries[name] = (url, digest.lower())
    except OSError:
        pass
    return entries

def fetch_lora(name, url, digest):
    """Downloads one listed LoRA, checks its SHA-256, then moves it into place."""
    import hashlib
    from urllib.parse import urlparse
    headers = {"User-Agent": "generate-video-worker"}
    if urlparse(url).hostname in ("civitai.com", "www.civitai.com"):
        token = os.getenv("CIVITAI_TOKEN", "").strip()
        if not token:
            raise ValueError("CIVITAI_TOKEN is not set on the endpoint, so Civitai LoRAs cannot be downloaded.")
        headers["Authorization"] = f"Bearer {token}"
    partial = os.path.join(LORA_DIR, f".{name}.part")
    started = time.time()
    attempts = 4
    for attempt in range(1, attempts + 1):
        sha = hashlib.sha256()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as response, open(partial, "wb") as out:
                while True:
                    chunk = response.read(1 << 20)
                    if not chunk:
                        break
                    sha.update(chunk)
                    out.write(chunk)
            if sha.hexdigest() != digest:
                raise ValueError(f"LoRA '{name}' does not match its pinned SHA-256.")
            os.replace(partial, os.path.join(LORA_DIR, name))
            break
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            # Server errors, rate limits and dropped connections are worth a retry;
            # a 4xx other than 429 (missing file, no access) is not.
            code = getattr(error, "code", None)
            if attempt == attempts or (code is not None and code != 429 and code < 500):
                raise RuntimeError(f"Could not download LoRA '{name}' after {attempt} attempt(s): {error}") from error
            logger.warning(f"LoRA {name}: attempt {attempt} failed ({error}); retrying")
            time.sleep(5 * attempt)
        finally:
            if os.path.exists(partial):
                os.remove(partial)
    logger.info(f"Fetched LoRA {name} in {time.time() - started:.0f} s")

def lora_file(name):
    """A LoRA file name from the request: built in, or listed in loras.txt (fetched on first use)."""
    if not name:
        return None
    name = os.path.basename(str(name))
    if os.path.isfile(os.path.join(LORA_DIR, name)):
        return name
    listed = lora_list().get(name)
    if not listed:
        raise ValueError(f"LoRA '{name}' is not in this worker image or its loras.txt.")
    fetch_lora(name, *listed)
    return name

def load_workflow(workflow_path):
    with open(workflow_path, 'r') as file:
        return json.load(file)

def handler(job):
    job_input = job.get("input", {})
    task_id = f"task_{uuid.uuid4()}"
    try:
        return run_job(job_input, task_id)
    finally:
        # The input images were written here; keep nothing between jobs.
        shutil.rmtree(task_id, ignore_errors=True)

def run_job(job_input, task_id):

    # Only the field names: the input holds the image and the prompt, which
    # must not end up in the worker logs on Runpod.
    logger.info(f"Received job with fields: {sorted(job_input)}")

    # Images are accepted only as base64 in the request: the worker never
    # fetches URLs or reads paths it is given.
    for refused in ("image_path", "image_url", "end_image_path", "end_image_url"):
        if refused in job_input:
            return {"error": f"'{refused}' is not accepted; send the image as image_base64."}
    if "image_base64" not in job_input:
        return {"error": "image_base64 is required."}
    image_path = process_input(job_input["image_base64"], task_id, "input_image.jpg", "base64")

    end_image_path_local = None
    if "end_image_base64" in job_input:
        end_image_path_local = process_input(job_input["end_image_base64"], task_id, "end_image.jpg", "base64")
    
    # LoRA 설정 확인 - 배열로 받아서 처리
    lora_pairs = job_input.get("lora_pairs", [])
    
    # 최대 4개 LoRA까지 지원
    lora_count = min(len(lora_pairs), 4)
    if lora_count > len(lora_pairs):
        logger.warning(f"LoRA 개수가 {len(lora_pairs)}개입니다. 최대 4개까지만 지원됩니다. 처음 4개만 사용합니다.")
        lora_pairs = lora_pairs[:4]
    
    # 워크플로우 파일 선택 (end_image_*가 있으면 FLF2V 워크플로 사용)
    workflow_file = "/new_Wan22_flf2v_api.json" if end_image_path_local else "/new_Wan22_api.json"
    logger.info(f"Using {'FLF2V' if end_image_path_local else 'single'} workflow with {lora_count} LoRA pairs")
    
    prompt = load_workflow(workflow_file)
    for node in prompt.values():
        if "attention_mode" in node.get("inputs", {}):
            node["inputs"]["attention_mode"] = attention_mode
    
    length = job_input.get("length", 81)
    steps = job_input.get("steps", 10)

    prompt["244"]["inputs"]["image"] = image_path
    prompt["541"]["inputs"]["num_frames"] = length
    prompt["135"]["inputs"]["positive_prompt"] = job_input["prompt"]
    prompt["135"]["inputs"]["negative_prompt"] = job_input.get("negative_prompt", "bright tones, overexposed, static, blurred details, subtitles, style, works, paintings, images, static, overall gray, worst quality, low quality, JPEG compression residue, ugly, incomplete, extra fingers, poorly drawn hands, poorly drawn faces, deformed, disfigured, misshapen limbs, fused fingers, still picture, messy background, three legs, many people in the background, walking backwards")
    prompt["220"]["inputs"]["seed"] = job_input["seed"]
    prompt["540"]["inputs"]["seed"] = job_input["seed"]
    prompt["540"]["inputs"]["cfg"] = job_input["cfg"]
    # 해상도(폭/높이) 16배수 보정
    original_width = job_input["width"]
    original_height = job_input["height"]
    adjusted_width = to_nearest_multiple_of_16(original_width)
    adjusted_height = to_nearest_multiple_of_16(original_height)
    if adjusted_width != original_width:
        logger.info(f"Width adjusted to nearest multiple of 16: {original_width} -> {adjusted_width}")
    if adjusted_height != original_height:
        logger.info(f"Height adjusted to nearest multiple of 16: {original_height} -> {adjusted_height}")
    prompt["235"]["inputs"]["value"] = adjusted_width
    prompt["236"]["inputs"]["value"] = adjusted_height
    prompt["498"]["inputs"]["context_overlap"] = job_input.get("context_overlap", 48)
    prompt["498"]["inputs"]["context_frames"] = length

    # Steps and the high-noise pass. Upstream wrote these to nodes 834/829,
    # which these workflows do not have, so every clip ran a fixed 8 steps.
    # In these workflows node 569 is the total step count, 575 the step where
    # the high-noise model hands over to the low-noise one, 570 the high-noise
    # guidance schedule and 279 lora_0 the high-noise Lightning (speed-up)
    # LoRA. The high-noise pass decides how much happens in the clip:
    # Lightning at full strength and guidance 1 make clips nearly static.
    total_steps = int(job_input.get("steps", 8))
    total_steps = max(2, min(40, total_steps))
    high_steps = int(job_input.get("high_steps", total_steps // 2))
    high_steps = max(1, min(total_steps - 1, high_steps))
    high_cfg = float(job_input.get("high_cfg", 2.0))
    high_cfg = max(1.0, min(8.0, high_cfg))
    high_lightning = float(job_input.get("high_lightning", 1.0))
    high_lightning = max(0.0, min(2.0, high_lightning))
    prompt["569"]["inputs"]["value"] = total_steps
    prompt["575"]["inputs"]["value"] = high_steps
    prompt["570"]["inputs"]["cfg_scale_start"] = high_cfg
    prompt["570"]["inputs"]["cfg_scale_end"] = high_cfg
    # Applies to the whole high-noise pass (upstream: only its first 1%).
    prompt["570"]["inputs"]["end_percent"] = 1.0
    if high_lightning == 0:
        prompt["279"]["inputs"]["lora_0"] = "none"
    else:
        prompt["279"]["inputs"]["strength_0"] = high_lightning
    logger.info(f"Steps {total_steps} (high-noise {high_steps}), high-noise cfg {high_cfg}, high-noise Lightning {high_lightning}")

    # 엔드 이미지가 있는 경우 617번 노드에 경로 적용 (FLF2V 전용)
    if end_image_path_local:
        prompt["617"]["inputs"]["image"] = end_image_path_local
    
    # LoRA 설정 적용 - HIGH LoRA는 노드 279, LOW LoRA는 노드 553
    if lora_count > 0:
        # HIGH LoRA 노드 (279번)
        high_lora_node_id = "279"
        
        # LOW LoRA 노드 (553번)
        low_lora_node_id = "553"
        
        # 입력받은 LoRA pairs 적용 (lora_1부터 시작)
        for i, lora_pair in enumerate(lora_pairs):
            if i < 4:  # 최대 4개까지만
                lora_high = lora_file(lora_pair.get("high"))
                lora_low = lora_file(lora_pair.get("low"))
                lora_high_weight = lora_pair.get("high_weight", 1.0)
                lora_low_weight = lora_pair.get("low_weight", 1.0)
                
                # HIGH LoRA 설정 (노드 279번, lora_1부터 시작)
                if lora_high:
                    prompt[high_lora_node_id]["inputs"][f"lora_{i+1}"] = lora_high
                    prompt[high_lora_node_id]["inputs"][f"strength_{i+1}"] = lora_high_weight
                    logger.info(f"LoRA {i+1} HIGH applied to node 279: {lora_high} with weight {lora_high_weight}")
                
                # LOW LoRA 설정 (노드 553번, lora_1부터 시작)
                if lora_low:
                    prompt[low_lora_node_id]["inputs"][f"lora_{i+1}"] = lora_low
                    prompt[low_lora_node_id]["inputs"][f"strength_{i+1}"] = lora_low_weight
                    logger.info(f"LoRA {i+1} LOW applied to node 553: {lora_low} with weight {lora_low_weight}")

    ws_url = f"ws://{server_address}:8188/ws?clientId={client_id}"
    logger.info(f"Connecting to WebSocket: {ws_url}")
    
    # 먼저 HTTP 연결이 가능한지 확인
    http_url = f"http://{server_address}:8188/"
    logger.info(f"Checking HTTP connection to: {http_url}")
    
    # HTTP 연결 확인 (최대 1분)
    max_http_attempts = 180
    for http_attempt in range(max_http_attempts):
        try:
            import urllib.request
            response = urllib.request.urlopen(http_url, timeout=5)
            logger.info(f"HTTP 연결 성공 (시도 {http_attempt+1})")
            break
        except Exception as e:
            logger.warning(f"HTTP 연결 실패 (시도 {http_attempt+1}/{max_http_attempts}): {e}")
            if http_attempt == max_http_attempts - 1:
                raise Exception("ComfyUI 서버에 연결할 수 없습니다. 서버가 실행 중인지 확인하세요.")
            time.sleep(1)
    
    ws = websocket.WebSocket()
    # 웹소켓 연결 시도 (최대 3분)
    max_attempts = int(180/5)  # 3분 (1초에 한 번씩 시도)
    for attempt in range(max_attempts):
        import time
        try:
            ws.connect(ws_url)
            logger.info(f"웹소켓 연결 성공 (시도 {attempt+1})")
            break
        except Exception as e:
            logger.warning(f"웹소켓 연결 실패 (시도 {attempt+1}/{max_attempts}): {e}")
            if attempt == max_attempts - 1:
                raise Exception("웹소켓 연결 시간 초과 (3분)")
            time.sleep(5)
    videos = get_videos(ws, prompt)
    ws.close()

    # 이미지가 없는 경우 처리
    for node_id in videos:
        if videos[node_id]:
            return {"video": videos[node_id][0]}
    
    return {"error": "비디오를를 찾을 수 없습니다."}

runpod.serverless.start({"handler": handler})