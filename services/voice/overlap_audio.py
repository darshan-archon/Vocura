"""Experimental level expansion for long, mono 16 kHz signed 16-bit utterances."""
import numpy as np


def expand(pcm):
    """Attenuate quieter 32 ms frames relative to the upper quartile. Does not separate speakers."""
    a = np.frombuffer(pcm, "<i2").astype(float)
    n = 512
    hop = 128
    b = np.pad(a, (n, n))
    w = np.hanning(n)
    frames = np.lib.stride_tricks.sliding_window_view(b, n)[::hop] * w
    spectrum = np.fft.rfft(frames)
    energy = np.mean(np.abs(spectrum)**2, axis=1)
    gain = .18 + .82 * energy / (energy + np.quantile(energy, .75) * .42 + 1e-10)
    out = np.zeros_like(b)
    # Sum of four overlapped squared Hann windows (hop = n/4) is about 1.497.
    for i, frame in enumerate(np.fft.irfft(spectrum * gain[:, None])):
        out[i * hop:i * hop + n] += frame * w / 1.497
    return np.clip(out[n:-n], -32768, 32767).round().astype("<i2").tobytes()
