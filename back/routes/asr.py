"""
ASR 语音识别接口 —— FunASR 离线中文识别
路由：
  POST /api/asr/transcribe  上传音频 (FormData key=audio)，返回文字
  GET  /api/asr/config      检查模型/ffmpeg 就绪状态

模型：AutoModel(model='paraformer-zh', device='cpu')
音频链路：MediaRecorder webm → pydub+ffmpeg → 16kHz 单声道 WAV → FunASR

依赖：funasr, torch, pydub  |  系统：ffmpeg
"""
import os
import io
import time
import tempfile
import logging
import threading
import traceback
import subprocess

from flask import Blueprint, request, jsonify

log = logging.getLogger(__name__)
asr_bp = Blueprint('asr', __name__)

# ============== 🔧 ffmpeg 路径自动发现（版本号通配，队友 clone 后自动能跑） ==============
import glob as _glob

def _find_ffmpeg_dir():
    """扫描所有可能位置，返回 ffmpeg.exe 完整路径（找到）或 None"""
    # 1. env 覆盖
    env = os.environ.get('FFMPEG_PATH', '').strip()
    if env and os.path.exists(env):
        log.info('[ASR] ✅ ffmpeg 来自环境变量 FFMPEG_PATH=%s', env)
        return env

    # 2. where / which（PATH 里找）
    try:
        r = subprocess.run(['where' if os.name == 'nt' else 'which', 'ffmpeg'],
                          capture_output=True, text=True, timeout=3)
        if r.returncode == 0:
            first = r.stdout.strip().splitlines()[0]
            if first and os.path.exists(first):
                log.info('[ASR] ✅ ffmpeg 来自系统 PATH: %s', first)
                return first
    except Exception:
        pass

    # 3. winget 私有目录 glob 扫描（版本号不固定：9.1 / 9.2 / 10.0 ...）
    if os.name == 'nt':
        winget_root = os.path.join(os.environ.get('LOCALAPPDATA', ''),
                                   'Microsoft', 'WinGet', 'Packages')
        if os.path.isdir(winget_root):
            # ⭐ 关键：glob 通配版本号
            for pat in ['Gyan.FFmpeg_*', 'Gyan.FFmpeg_Microsoft.Winget.Source_*']:
                matches = _glob.glob(os.path.join(winget_root, pat, '*', 'bin', 'ffmpeg.exe'))
                if matches:
                    m = matches[0]
                    log.info('[ASR] ✅ ffmpeg 来自 winget (glob 扫描): %s', m)
                    return m

    # 4. 手动安装常见位置
    for c in [r'C:\ffmpeg\bin\ffmpeg.exe', r'D:\ffmpeg\bin\ffmpeg.exe',
              os.path.join(os.path.expanduser('~'), 'scoop', 'apps', 'ffmpeg', 'current', 'bin', 'ffmpeg.exe')]:
        if os.path.exists(c):
            log.info('[ASR] ✅ ffmpeg 来自常见路径: %s', c)
            return c

    log.warning('[ASR] ❌ 未找到 ffmpeg！winget 扫描目录=%s',
                os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Microsoft', 'WinGet', 'Packages'))
    return None

FFMPEG_EXE = _find_ffmpeg_dir()
if FFMPEG_EXE:
    _ffmpeg_dir = os.path.dirname(FFMPEG_EXE)
    # 🔴 注入 PATH，让 FunASR 内部 subprocess.run(['ffmpeg', ...]) 也能找到
    if _ffmpeg_dir not in os.environ.get('PATH', ''):
        os.environ['PATH'] = _ffmpeg_dir + os.pathsep + os.environ.get('PATH', '')
        log.info('[ASR] ✅ 已注入 PATH（FunASR 内部可用）')
else:
    log.error('[ASR] ❌ 彻底没找到 ffmpeg！请执行: winget install Gyan.FFmpeg')

# ============== 🔨 全局模型（启动时后台加载一次） ==============
ASR_MODEL = None
ASR_LOADING = False
ASR_LOAD_ERROR = None

def _load_model_async():
    """后台线程加载 FunASR，不阻塞 Flask 启动"""
    global ASR_MODEL, ASR_LOADING, ASR_LOAD_ERROR
    ASR_LOADING = True
    t0 = time.time()
    try:
        from funasr import AutoModel
        log.info('[ASR] 🚀 FunASR 模型开始加载（首次 ~30-60s，后续缓存 ~5s）…')
        model = AutoModel(model='paraformer-zh', device='cpu')
        ASR_MODEL = model
        dt = time.time() - t0
        log.info('[ASR] ✅ FunASR paraformer-zh 加载完成，耗时 %.1fs', dt)
    except Exception as e:
        ASR_LOAD_ERROR = str(e)
        log.error('[ASR] ❌ FunASR 加载失败: %s', e)
        log.error(traceback.format_exc())
    finally:
        ASR_LOADING = False

# 模块 import 时立刻起后台线程
try:
    threading.Thread(target=_load_model_async, daemon=True).start()
except Exception as e:
    log.warning('[ASR] 后台线程启动失败: %s', e)

# ============== 🎬 音频转码 ==============
def _has_ffmpeg():
    try:
        r = subprocess.run([FFMPEG_EXE, '-version'], capture_output=True, timeout=2)
        return r.returncode == 0
    except Exception:
        return False

def _transcode_to_wav_file(raw_bytes: bytes) -> str:
    """任意音频字节 → 16kHz 单声道 16bit PCM WAV 临时文件路径

    ⭐ 全部走文件 I/O，零 pipe，彻底绕开 Windows pipe 天生不稳的问题。
    ffmpeg 读源文件、写目标文件，写完 wave 模块秒级验证头有效性。
    返回 wav_path（调用方负责清理）；失败返回 None。
    """
    import wave as _wave
    src_path = None
    dst_path = None
    try:
        # 1. 原始字节 → 临时源文件（扩展名随便，ffmpeg 自动探测）
        fd1, src_path = tempfile.mkstemp(prefix='asr_src_', suffix='.webm')
        os.close(fd1)
        with open(src_path, 'wb') as f:
            f.write(raw_bytes)

        # 2. 预创建输出路径
        fd2, dst_path = tempfile.mkstemp(prefix='asr_out_', suffix='.wav')
        os.close(fd2)

        # 3. ffmpeg：文件 → 文件（无 pipe）
        proc = subprocess.run(
            [FFMPEG_EXE, '-nostdin', '-hide_banner', '-loglevel', 'error',
             '-y',
             '-i', src_path,
             '-ar', '16000', '-ac', '1', '-sample_fmt', 's16',
             dst_path],
            capture_output=True, timeout=20
        )
        if proc.returncode != 0:
            log.error('[ASR] ffmpeg 文件转码失败 rc=%d: %s', proc.returncode,
                      proc.stderr.decode(errors='ignore')[:400])
            return None

        # 4. ⭐ Python 标准库 wave 验证 wav 文件头（秒级）
        if not os.path.exists(dst_path) or os.path.getsize(dst_path) < 1000:
            log.error('[ASR] wav 输出太小或不存在')
            return None
        with _wave.open(dst_path, 'rb') as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            dur = frames / rate if rate > 0 else 0
        log.info('[ASR] 🎵 ffmpeg 文件转码 ok (%.1fs, %dch, %dHz, %dbit) size=%dB',
                 dur, ch, rate, sw * 8, os.path.getsize(dst_path))
        return dst_path
    except Exception as e:
        log.error('[ASR] 转码异常: %s', e)
        return None
    finally:
        if src_path and os.path.exists(src_path):
            try:
                os.remove(src_path)
            except Exception:
                pass

    # pydub 降级（仅当 ffmpeg 不可用时）
    try:
        from pydub import AudioSegment
        seg = AudioSegment.from_file(io.BytesIO(raw_bytes))
        seg = seg.set_frame_rate(16000).set_channels(1).set_sample_width(2)
        out = io.BytesIO()
        seg.export(out, format='wav')
        log.info('[ASR] 🎵 pydub 转码 ok %d→%dB', len(raw_bytes), len(out.getvalue()))
        return out.getvalue()
    except Exception as e:
        log.warning('[ASR] pydub 降级也失败: %s', e)

    log.warning('[ASR] 转码全失败，原样传递 (%dB)', len(raw_bytes))
    return raw_bytes

# ============== 🚏 Flask 路由 ==============
@asr_bp.route('/transcribe', methods=['POST'])
def transcribe():
    # 0. 环境就绪检查
    if ASR_LOADING:
        return jsonify({'code': 503, 'msg': 'FunASR 模型加载中（首次 ~30s），请稍等'}), 503
    if ASR_MODEL is None:
        return jsonify({'code': 500, 'msg': f'模型未就绪: {ASR_LOAD_ERROR or "未知"}'}), 500
    if not FFMPEG_EXE:
        return jsonify({'code': 503, 'msg': 'ffmpeg 未找到！请先执行: winget install Gyan.FFmpeg'}), 503

    # 2. 收音频
    audio_file = request.files.get('audio')
    if audio_file:
        raw = audio_file.read()
    elif request.data and len(request.data) > 200:
        raw = request.data
    else:
        return jsonify({'code': 400, 'msg': '未收到音频数据'}), 400

    if len(raw) < 500:
        return jsonify({'code': 400, 'msg': '音频太短，请说点什么'}), 400

    log.info('[ASR] 📥 收到 %.1f KB 音频', len(raw) / 1024)

    # ⭐ Sanity check：前端 MediaRecorder 有时会录出只有 webm 文件头的空壳（3-5KB）
    # 正常 1 秒 webm/opus 应该有 10-20KB，小于 10KB 说明没录到有效声音
    if len(raw) < 10240:
        log.warning('[ASR] ⚠️ 音频太小 (%.1f KB)，可能没录到有效声音', len(raw) / 1024)
        return jsonify({'code': 400, 'msg': '录音数据太少，没录到有效声音，请靠近麦克风再试'}), 400

    t0 = time.time()

    wav_path = None
    try:
        # 3. 转码（全文件 I/O，零 pipe）
        wav_path = _transcode_to_wav_file(raw)
        if not wav_path:
            return jsonify({'code': 500, 'msg': '音频转码失败（ffmpeg 无法解码原始音频）'}), 500

        # 4. FunASR 识别
        result = ASR_MODEL.generate(input=wav_path)
        log.info('[ASR] FunASR raw 返回: %s', result)

        # FunASR 返回可能是 [{'text': '...'}] 或 [{'sentence_info': [...]}]
        text = ''
        if result and len(result) > 0:
            item = result[0]
            if isinstance(item, dict):
                text = item.get('text', '') or item.get('sentence', '') or ''
            elif isinstance(item, list) and len(item) > 0:
                text = str(item[0]) if not isinstance(item[0], dict) else item[0].get('text', '')

        text = text.strip()
        dt = time.time() - t0
        log.info('[ASR] ✅ 识别结果: "%s" (耗时 %.1fs)', text, dt)

        if not text:
            return jsonify({'code': 201, 'msg': '未识别到有效文字', 'text': ''})

        return jsonify({'code': 200, 'text': text, 'cost_ms': int(dt * 1000)})

    except Exception as e:
        log.error('[ASR] ❌ 识别异常: %s', e)
        log.error(traceback.format_exc())
        return jsonify({'code': 500, 'msg': f'识别失败: {str(e)[:200]}'}), 500
    finally:
        # 5. 清理临时文件
        if wav_path and os.path.exists(wav_path):
            try:
                os.unlink(wav_path)
            except Exception:
                pass

@asr_bp.route('/config', methods=['GET'])
def asr_config():
    return jsonify({
        'model_loading': ASR_LOADING,
        'model_ready': ASR_MODEL is not None,
        'model_error': ASR_LOAD_ERROR,
        'ffmpeg': _has_ffmpeg(),
        'engine': 'FunASR paraformer-zh (CPU)',
    })