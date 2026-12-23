"""A small numpy/scipy stand-in for the parts of librosa that analyze.py uses, so audio analysis works in the packaged
exe (librosa pulls in numba/llvmlite and is not bundled). ``analyze.py`` does ``import librosa`` first and falls back to
this module; the function names and shapes follow librosa's, the numbers are close but not identical.
"""
from __future__ import annotations

import wave
from types import SimpleNamespace

import numpy as np

N_FFT, HOP = 2048, 512


def load(path, sr=22050, mono=True):
    """PCM wav (what ffmpeg writes) -> float32 in [-1, 1]; shape (n,) when mono else (channels, n)."""
    with wave.open(str(path), "rb") as w:
        ch, width, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if width != 2:
        raise ValueError(f"{path}: expected 16-bit PCM wav, got {8 * width}-bit (convert it with ffmpeg first)")
    y = np.frombuffer(raw, dtype="<i2").astype(np.float32).reshape(-1, ch).T / 32768.0
    if rate != sr and y.shape[1]:
        from scipy.signal import resample_poly
        from math import gcd
        g = gcd(int(rate), int(sr))
        y = resample_poly(y, int(sr) // g, int(rate) // g, axis=1).astype(np.float32)
    if mono:
        y = y.mean(axis=0)
    return y, sr


def _frames(y, n_fft, hop):
    y = np.pad(y, (n_fft // 2, n_fft // 2), mode="reflect") if len(y) > n_fft // 2 else np.pad(y, (n_fft // 2, n_fft // 2))
    n = 1 + max(0, (len(y) - n_fft) // hop)
    idx = np.arange(n_fft)[None, :] + hop * np.arange(n)[:, None]
    return y[idx]


def _stft_mag(y, n_fft=N_FFT, hop=HOP):
    win = np.hanning(n_fft).astype(np.float32)
    return np.abs(np.fft.rfft(_frames(y, n_fft, hop) * win, axis=1)).T   # (freq, frames)


def times_like(x, sr=22050, hop_length=HOP):
    return np.arange(len(x)) * hop_length / sr


def onset_strength(y, sr=22050, hop_length=HOP, **_):
    """Half-wave rectified spectral flux on a log-magnitude spectrogram (like librosa's default)."""
    if len(y) < N_FFT:
        return np.zeros(1)
    S = np.log1p(10.0 * _stft_mag(y, hop=hop_length))
    flux = np.maximum(0.0, np.diff(S, axis=1)).mean(axis=0)
    return np.concatenate([[0.0], flux])


def _rms(y, frame_length=2048, hop_length=512, **_):
    if len(y) == 0:
        return np.zeros((1, 1))
    fr = _frames(y.astype(np.float32), frame_length, hop_length)
    return np.sqrt((fr ** 2).mean(axis=1))[None, :]


def _bandwidth(y, sr=22050, hop_length=HOP, **_):
    if len(y) < N_FFT:
        return np.zeros((1, 1))
    S = _stft_mag(y, hop=hop_length)
    f = np.fft.rfftfreq(N_FFT, 1.0 / sr)[:, None]
    p = S / (S.sum(axis=0, keepdims=True) + 1e-9)
    cen = (f * p).sum(axis=0, keepdims=True)
    return np.sqrt((p * (f - cen) ** 2).sum(axis=0))[None, :]


def _beat_track(y=None, sr=22050, units="time", hop_length=HOP, **_):
    """Tempo from the autocorrelation of the onset envelope (60-200 BPM, favouring ~120), beats on the best phase."""
    env = onset_strength(y, sr, hop_length)
    if len(env) < 32 or not np.any(env):
        return 0.0, np.array([])
    fps = sr / hop_length
    e = env - env.mean()
    ac = np.correlate(e, e, mode="full")[len(e) - 1:]
    lo, hi = int(fps * 60 / 200), int(fps * 60 / 60)
    lags = np.arange(lo, min(hi, len(ac) - 1) + 1)
    if not len(lags):
        return 0.0, np.array([])
    bpm = 60.0 * fps / lags
    prior = np.exp(-0.5 * (np.log2(bpm / 120.0) / 1.0) ** 2)
    lag = lags[int(np.argmax(ac[lags] * prior))]
    period = float(lag)
    best_phase, best = 0.0, -1.0
    for ph in np.arange(0, period, max(1.0, period / 48)):
        pos = np.arange(ph, len(env), period).astype(int)
        s = env[pos[pos < len(env)]].sum()
        if s > best:
            best, best_phase = s, ph
    frames = np.arange(best_phase, len(env), period)
    beats = frames * hop_length / sr if units == "time" else frames.astype(int)
    return 60.0 * fps / period, np.asarray(beats)


beat = SimpleNamespace(beat_track=_beat_track)
onset = SimpleNamespace(onset_strength=onset_strength)
feature = SimpleNamespace(rms=_rms, spectral_bandwidth=_bandwidth)
