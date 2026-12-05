#!/usr/bin/env python3
"""
Capture IQ samples with rtl_sdr while triggering a Flipper Zero waterfall script
and render the received RF spectrogram to a PNG image.
"""
import argparse
import os
import subprocess
import tempfile
import time
import numpy as np
import serial
from PIL import Image


def render_waterfall(iq_path, out_png, sample_rate, f_min_offset, f_max_offset, fft_size=1024, block_frames=35):
    raw = np.fromfile(iq_path, dtype=np.uint8).astype(np.float32)
    iq = (raw[0::2] - 127.5) + 1j * (raw[1::2] - 127.5)

    n_frames = len(iq) // fft_size
    win = np.hanning(fft_size)
    spec = np.empty((n_frames, fft_size), dtype=np.float32)
    for i in range(n_frames):
        seg = iq[i * fft_size:(i + 1) * fft_size] * win
        fft = np.fft.fftshift(np.fft.fft(seg))
        spec[i] = 10.0 * np.log10(np.abs(fft) ** 2 + 1e-6)

    n_rows = n_frames // block_frames
    wf = np.percentile(spec[:n_rows * block_frames].reshape(n_rows, block_frames, fft_size), 95, axis=1)

    freqs = np.fft.fftshift(np.fft.fftfreq(fft_size, 1.0 / sample_rate))
    mask = (freqs >= f_min_offset) & (freqs <= f_max_offset)
    wf_crop = wf[:, mask][::-1, :]

    floor = float(np.median(wf_crop))
    vmin = floor + 4.0
    vmax = max(vmin + 24.0, float(np.percentile(wf_crop, 99.6)))
    norm = np.clip((wf_crop - vmin) / (vmax - vmin), 0.0, 1.0)

    r = np.clip(norm * 2.4 - 0.6, 0.0, 1.0)
    g = np.clip(norm * 2.2 - 0.35, 0.0, 1.0)
    b = np.clip(0.35 + norm * 1.4 - np.maximum(0.0, norm - 0.55) * 2.8, 0.0, 1.0)
    rgb = (np.stack([r, g, b], axis=-1) * 255).astype(np.uint8)

    im = Image.fromarray(rgb)
    im = im.resize((720, 520), Image.Resampling.NEAREST)
    im.save(out_png)
    print(f"Floor: {floor:.1f} dB, peak: {wf_crop.max():.1f} dB, saved {out_png}")


def main():
    ap = argparse.ArgumentParser(description="Capture Flipper CC1101 waterfall output with RTL-SDR.")
    ap.add_argument("--port", default="/dev/ttyACM0", help="Flipper Zero serial port")
    ap.add_argument("--script", default="/ext/apps/Scripts/rf_waterfall.js", help="Flipper JS path on SD card")
    ap.add_argument("--sdr-freq", type=int, default=433920000, help="RTL-SDR center frequency in Hz")
    ap.add_argument("--sample-rate", type=int, default=1024000, help="RTL-SDR sample rate in S/s")
    ap.add_argument("--gain", default="10", help="RTL-SDR LNA gain in dB")
    ap.add_argument("--duration", type=float, default=6.5, help="Capture duration in seconds")
    ap.add_argument("--crop-min", type=int, default=-140000, help="Left crop offset from SDR center in Hz")
    ap.add_argument("--crop-max", type=int, default=-5000, help="Right crop offset from SDR center in Hz")
    ap.add_argument("--out", default="captured_waterfall.png", help="Output PNG path")
    args = ap.parse_args()

    with tempfile.NamedTemporaryFile(suffix=".iq", delete=False) as tf:
        iq_path = tf.name

    try:
        n_samples = int(args.sample_rate * args.duration)
        proc = subprocess.Popen(
            ["rtl_sdr", "-f", str(args.sdr_freq), "-s", str(args.sample_rate), "-g", str(args.gain), "-n", str(n_samples), iq_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        time.sleep(1.5)

        ser = serial.Serial(args.port, 230400, timeout=0.3)
        ser.dtr = True
        time.sleep(0.1)
        ser.reset_input_buffer()
        ser.write(f"js {args.script}\r\n".encode())

        proc.communicate(timeout=args.duration + 15)
        time.sleep(0.3)
        print(ser.read(ser.in_waiting).decode("utf-8", errors="replace").strip())
        ser.close()

        render_waterfall(iq_path, args.out, args.sample_rate, args.crop_min, args.crop_max)
    finally:
        if os.path.exists(iq_path):
            os.remove(iq_path)


if __name__ == "__main__":
    main()
