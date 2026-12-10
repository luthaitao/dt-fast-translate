"""语音录入：sherpa-onnx + SenseVoice 中英双语离线识别。

模型首次运行时自动下载（约 70MB，int8 量化版），
保存到 %LOCALAPPDATA%\\DesktopTranslator\\model\\。
录音用 sounddevice，16kHz 单声道，点一下开始、再点一下停止。
"""
import os
import re
import threading

import requests
import sounddevice as sd

MODEL_REPO = "csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17"
MODEL_FILES = ("model.int8.onnx", "tokens.txt")
MIRRORS = ("https://hf-mirror.com", "https://huggingface.co")
SAMPLE_RATE = 16000

MODEL_DIR = os.path.join(
    os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "DesktopTranslator", "model"
)

_TAG_RE = re.compile(r"<\|[^|]*\|>")


def model_ready() -> bool:
    return all(
        os.path.isfile(os.path.join(MODEL_DIR, f)) and os.path.getsize(os.path.join(MODEL_DIR, f)) > 0
        for f in MODEL_FILES
    )


def download_model(progress_cb=None):
    """下载模型文件。progress_cb(filename, downloaded_bytes, total_bytes)。"""
    os.makedirs(MODEL_DIR, exist_ok=True)
    for fname in MODEL_FILES:
        dst = os.path.join(MODEL_DIR, fname)
        if os.path.isfile(dst) and os.path.getsize(dst) > 0:
            continue
        last_err = None
        for base in MIRRORS:
            url = f"{base}/{MODEL_REPO}/resolve/main/{fname}"
            try:
                with requests.get(url, stream=True, timeout=30) as r:
                    r.raise_for_status()
                    total = int(r.headers.get("Content-Length", 0))
                    tmp = dst + ".tmp"
                    got = 0
                    with open(tmp, "wb") as f:
                        for chunk in r.iter_content(chunk_size=1 << 20):
                            f.write(chunk)
                            got += len(chunk)
                            if progress_cb:
                                progress_cb(fname, got, total)
                    os.replace(tmp, dst)
                last_err = None
                break
            except Exception as e:  # noqa: BLE001 - 换镜像重试
                last_err = e
        if last_err is not None:
            raise RuntimeError(f"模型 {fname} 下载失败：{last_err}")


class SpeechRecognizer:
    """按下开始、再按停止的录音识别器。"""

    def __init__(self):
        self._recognizer = None
        self._lock = threading.Lock()
        self._recording = False
        self._frames = []
        self._stream = None

    def _ensure_recognizer(self):
        if self._recognizer is None:
            import sherpa_onnx

            self._recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                model=os.path.join(MODEL_DIR, "model.int8.onnx"),
                tokens=os.path.join(MODEL_DIR, "tokens.txt"),
                num_threads=2,
                sample_rate=SAMPLE_RATE,
                feature_dim=80,
                decoding_method="greedy_search",
                debug=False,
                provider="cpu",
                language="auto",
                use_itn=True,
            )

    @property
    def is_recording(self) -> bool:
        return self._recording

    def start(self):
        """开始录音（后台线程由 sounddevice 回调驱动）。"""
        with self._lock:
            if self._recording:
                return
            self._frames = []

            def _callback(indata, frames, time_info, status):
                self._frames.append(indata.copy())

            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=_callback
            )
            self._stream.start()
            self._recording = True

    def snapshot_frames(self):
        """获取当前已录音频的快照（供流式识别线程使用）。"""
        with self._lock:
            return list(self._frames)

    def recognize_frames(self, frames) -> str:
        """识别音频帧列表，返回文本。供录音过程中的增量识别调用。"""
        import numpy as np

        if not frames:
            return ""
        samples = np.concatenate(frames, axis=0).reshape(-1)
        if len(samples) < SAMPLE_RATE // 4:
            return ""
        self._ensure_recognizer()
        stream = self._recognizer.create_stream()
        stream.accept_waveform(SAMPLE_RATE, samples)
        self._recognizer.decode_stream(stream)
        return _TAG_RE.sub("", stream.result.text).strip()

    def stop_and_recognize(self) -> str:
        """停止录音并识别，返回文本。无语音返回空串。"""
        with self._lock:
            if not self._recording:
                return ""
            self._recording = False
            self._stream.stop()
            self._stream.close()
            frames = self._frames
            self._frames = []
        return self.recognize_frames(frames)
