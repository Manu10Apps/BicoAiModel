"""Simple stereo mastering chain: high-pass, compression, loudness, limiter."""
import numpy as np
import pyloudnorm as pyln
import soundfile as sf
from scipy.ndimage import minimum_filter1d, uniform_filter1d
from scipy.signal import butter, lfilter, resample_poly, sosfilt


def _stereo(x: np.ndarray) -> np.ndarray:
    x = np.atleast_2d(np.asarray(x, dtype=np.float64))
    if x.shape[0] < x.shape[1] and x.shape[0] <= 2:
        x = x.T
    if x.shape[1] == 1:
        return np.repeat(x, 2, axis=1)
    if x.shape[1] == 2:
        return x
    raise ValueError("Audio must be mono or stereo.")


def _resample(x: np.ndarray, sr: int, target_sr: int = 48000) -> tuple[np.ndarray, int]:
    x = _stereo(x)
    if sr == target_sr:
        return x, sr
    divisor = int(np.gcd(sr, target_sr))
    return resample_poly(x, target_sr // divisor, sr // divisor, axis=0), target_sr


def _compress(x, sr, threshold_db=-18.0, ratio=2.0, window_ms=30.0):
    a = np.exp(-1.0 / (sr * window_ms / 1000))
    power = lfilter([1 - a], [1, -a], np.max(x ** 2, axis=1))
    level = 10 * np.log10(power + 1e-12)
    gain_db = -np.maximum(level - threshold_db, 0) * (1 - 1 / ratio)
    return x * (10 ** (gain_db / 20))[:, None]


def _true_peak(x):
    return np.max(np.abs(resample_poly(x, 4, 1, axis=0)))


def _limit(x, sr, ceiling):
    win = int(sr * 0.005) | 1
    peak = np.maximum(np.max(np.abs(x), axis=1), 1e-12)
    gain = np.minimum(1.0, ceiling / peak)
    gain = uniform_filter1d(minimum_filter1d(gain, 2 * win - 1), win)  # look-ahead, no overshoot
    return x * gain[:, None]


def master(x: np.ndarray, sr: int, target_lufs: float = -14.0, ceiling_db: float = -1.0) -> np.ndarray:
    x, sr = _resample(x, sr, 48000)
    x = sosfilt(butter(2, 30, "highpass", fs=sr, output="sos"), x, axis=0)
    x = _compress(x, sr)
    meter = pyln.Meter(sr)
    loudness = meter.integrated_loudness(x)
    if not np.isfinite(loudness):
        raise ValueError("Audio is silent; nothing to master.")
    x = x * 10 ** ((target_lufs - loudness) / 20)
    ceiling = 10 ** (ceiling_db / 20)
    x = _limit(x, sr, ceiling)
    peak = _true_peak(x)  # catches peaks between samples
    return x * min(1.0, ceiling / peak)


def master_file(src: str, dst: str, **kw) -> str:
    audio, sr = sf.read(src, always_2d=True)
    target_sr = kw.pop("target_sr", 48000)
    if target_sr != 48000:
        raise ValueError("BicoX output sample rate must be 48000 Hz.")
    audio, sr = _resample(audio, sr, target_sr)
    sf.write(dst, master(audio, sr, **kw), target_sr, subtype="PCM_24")
    return dst


def write_raw_mix(src: str, dst: str, target_sr: int = 48000) -> str:
    audio, sr = sf.read(src, always_2d=True)
    if target_sr != 48000:
        raise ValueError("BicoX output sample rate must be 48000 Hz.")
    audio, sr = _resample(audio, sr, target_sr)
    sf.write(dst, audio, sr, subtype="PCM_24")
    return dst
