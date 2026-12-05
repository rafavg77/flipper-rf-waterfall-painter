#!/usr/bin/env python3
"""
Flipper Zero and external CC1101 RF Waterfall Painter.

Generates Flipper JavaScript code that drives an external Texas Instruments
CC1101 transceiver over SPI in unmodulated continuous wave mode, hopping across
frequencies to draw pixel art or multi-line text directly on an SDR waterfall.
"""
import argparse
import re
import time
import serial
from PIL import Image

FONT_5X7 = {
    'A': ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    'B': ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    'C': ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    'D': ["11100", "10010", "10001", "10001", "10001", "10010", "11100"],
    'E': ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    'F': ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    'G': ["01110", "10001", "10000", "10111", "10001", "10001", "01110"],
    'H': ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    'I': ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
    'J': ["00111", "00010", "00010", "00010", "10010", "10010", "01100"],
    'K': ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
    'L': ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    'M': ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    'N': ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    'O': ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    'P': ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    'Q': ["01110", "10001", "10001", "10001", "10101", "10010", "01101"],
    'R': ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    'S': ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    'T': ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    'U': ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    'V': ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
    'W': ["10001", "10001", "10001", "10101", "10101", "11011", "10001"],
    'X': ["10001", "10001", "01010", "00100", "01010", "10001", "10001"],
    'Y': ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
    'Z': ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
    '0': ["01110", "10011", "10101", "10101", "11001", "10001", "01110"],
    '1': ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    '2': ["01110", "10001", "00001", "00110", "01000", "10000", "11111"],
    '3': ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    '4': ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    '5': ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    '6': ["01110", "10000", "11110", "10001", "10001", "10001", "01110"],
    '7': ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    '8': ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    '9': ["01110", "10001", "10001", "01111", "00001", "00001", "01110"],
    '!': ["00100", "00100", "00100", "00100", "00100", "00000", "00100"],
    '-': ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
    ' ': ["000", "000", "000", "000", "000", "000", "000"],
}

INVADER = [
    "00100000100",
    "00010001000",
    "00111111100",
    "01101110110",
    "11111111111",
    "10111111101",
    "10100000101",
    "00011011000",
]

HEART = [
    "011000110",
    "111101111",
    "111111111",
    "111111111",
    "011111110",
    "001111100",
    "000111000",
    "000010000",
]


def wrap_lines(text, max_chars=8):
    raw_lines = re.split(r'\n|\\n|\|', text.strip())
    out = []
    for raw in raw_lines:
        words = raw.strip().split()
        if not words:
            continue
        cur = ""
        for word in words:
            if not cur:
                cur = word
            elif len(cur) + 1 + len(word) <= max_chars:
                cur += " " + word
            else:
                out.append(cur)
                cur = word
        if cur:
            out.append(cur)
    return out or ["HELLO"]


def text_to_bitmap(text, max_chars=8, line_gap=2):
    lines = [line.upper() for line in wrap_lines(text, max_chars=max_chars)]
    rendered = []
    max_w = 0
    for line in lines:
        char_rows = [""] * 7
        for idx, ch in enumerate(line):
            glyph = FONT_5X7.get(ch, FONT_5X7[' '])
            for r in range(7):
                char_rows[r] += glyph[r] + ("0" if idx < len(line) - 1 else "")
        w = len(char_rows[0])
        if w > max_w:
            max_w = w
        rendered.append(char_rows)

    rows = []
    for li, char_rows in enumerate(rendered):
        if li > 0:
            rows.extend(["0" * max_w] * line_gap)
        w = len(char_rows[0])
        pad_l = (max_w - w) // 2
        pad_r = max_w - w - pad_l
        for r in char_rows:
            rows.append(("0" * pad_l) + r + ("0" * pad_r))
    return rows


def image_to_bitmap(path, width=24, invert=False, threshold=128):
    im = Image.open(path).convert("L")
    aspect = im.height / im.width
    height = max(4, int(round(width * aspect)))
    im = im.resize((width, height), Image.Resampling.LANCZOS)
    rows = []
    for y in range(height):
        row = ""
        for x in range(width):
            val = im.getpixel((x, y))
            on = (val < threshold) if invert else (val >= threshold)
            row += "1" if on else "0"
        rows.append(row)
    return rows


def generate_js(bitmap, center_hz=433858000, step_hz=None, span_hz=96000, row_ms=500, pa_byte=0x34, flip_y=True):
    rows = list(reversed(bitmap)) if flip_y else list(bitmap)
    width = len(rows[0])
    if step_hz is None:
        step_hz = max(1500, int(round(span_hz / max(1, width - 1))))
    start_hz = center_hz - int((width - 1) * step_hz / 2)

    col_freqs = []
    for c in range(width):
        hz = start_hz + c * step_hz
        fw = int(round(hz * 65536 / 26000000))
        col_freqs.append([(fw >> 16) & 0xFF, (fw >> 8) & 0xFF, fw & 0xFF])

    center_fw = int(round(center_hz * 65536 / 26000000))
    cf2, cf1, cf0 = (center_fw >> 16) & 0xFF, (center_fw >> 8) & 0xFF, center_fw & 0xFF

    js_rows = [[i for i, ch in enumerate(r) if ch == "1"] for r in rows]

    lines = [
        'let spi = require("spi");',
        'function wreg(a, v) { spi.writeRead([a, v], 50); }',
        'function strobe(s) { spi.writeRead([s], 50); }',
        f'let f2 = [{",".join(str(x[0]) for x in col_freqs)}];',
        f'let f1 = [{",".join(str(x[1]) for x in col_freqs)}];',
        f'let f0 = [{",".join(str(x[2]) for x in col_freqs)}];',
        'strobe(0x30);',
        'delay(10);',
        'wreg(0x0B, 0x06); wreg(0x0C, 0x00);',
        'wreg(0x12, 0x30); wreg(0x08, 0x32);',
        'wreg(0x17, 0x00); wreg(0x18, 0x08);',
        'wreg(0x22, 0x10);',
        'wreg(0x23, 0xE9); wreg(0x24, 0x2A); wreg(0x25, 0x00); wreg(0x26, 0x1F);',
        'wreg(0x2C, 0x81); wreg(0x2D, 0x35); wreg(0x2E, 0x09);',
        f'wreg(0x3E, 0x{pa_byte:02X});',
        f'spi.writeRead([0x4D, {cf2}, {cf1}, {cf0}], 50);',
        'strobe(0x33);',
        'delay(10);',
        'function drawRow(cols, reps, dly) {',
        '  let n = cols.length;',
        '  if (n === 0) { strobe(0x36); delay(' + str(row_ms) + '); return; }',
        '  for (let p = 0; p < reps; p++) {',
        '    for (let i = 0; i < n; i++) {',
        '      let c = cols[i];',
        '      spi.writeRead([0x4D, f2[c], f1[c], f0[c]], 50);',
        '      strobe(0x35);',
        '      if (dly > 0) delay(dly);',
        '      strobe(0x36);',
        '    }',
        '  }',
        '}',
        'print("PAINT_START");',
    ]

    for cols in js_rows:
        n = len(cols)
        if n == 0:
            lines.append("drawRow([], 0, 0);")
        else:
            dly = 1 if n <= 10 else 0
            hop_ms = 4.6 if dly else 3.4
            reps = max(2, int(round(row_ms / (n * hop_ms))))
            lines.append(f"drawRow([{','.join(map(str, cols))}], {reps}, {dly});")

    lines += [
        'strobe(0x36);',
        'strobe(0x39);',
        'print("PAINT_DONE");',
    ]
    return "\n".join(lines) + "\n", step_hz


def upload_and_run(port, js_code, remote_path="/ext/apps/Scripts/rf_waterfall.js", run=True, repeat=1, pause=1.5):
    ser = serial.Serial(port, 230400, timeout=0.3)
    ser.dtr = True
    time.sleep(0.2)
    ser.reset_input_buffer()
    ser.write(b'\x03\r\n')
    time.sleep(0.3)
    ser.read(ser.in_waiting)

    ser.write(f'storage remove {remote_path}\r\n'.encode())
    time.sleep(0.25)
    ser.read(ser.in_waiting)

    ser.write(f'storage write {remote_path}\r\n'.encode())
    time.sleep(0.25)
    data = js_code.encode('utf-8')
    for i in range(0, len(data), 256):
        ser.write(data[i:i + 256])
        time.sleep(0.03)
    time.sleep(0.25)
    ser.write(b'\x03')

    t_drain = time.time()
    echo_buf = ""
    while time.time() - t_drain < 3.5:
        n = ser.in_waiting
        if n:
            echo_buf += ser.read(n).decode('utf-8', errors='replace')
            if ">:" in echo_buf[-12:]:
                break
        else:
            time.sleep(0.05)
    ser.reset_input_buffer()
    print(f"Uploaded {len(data)} bytes to {remote_path}")

    if run:
        for r in range(repeat):
            print(f"Transmitting pass {r + 1}/{repeat}...")
            ser.reset_input_buffer()
            ser.write(f'js {remote_path}\r\n'.encode())
            buf = ""
            t0 = time.time()
            while time.time() - t0 < 120:
                n = ser.in_waiting
                if n:
                    buf += ser.read(n).decode('utf-8', errors='replace')
                    if "Script done!" in buf or "ERROR" in buf:
                        time.sleep(0.2)
                        buf += ser.read(ser.in_waiting).decode('utf-8', errors='replace')
                        break
                else:
                    time.sleep(0.05)
            print(buf.strip())
            if r + 1 < repeat:
                time.sleep(pause)
    ser.close()


def main():
    ap = argparse.ArgumentParser(description="Draw text or images on an SDR waterfall via Flipper Zero and external CC1101.")
    ap.add_argument("--port", default="/dev/ttyACM0", help="Flipper Zero USB serial port")
    ap.add_argument("--text", help="Text to paint, auto-wrapped across lines or split with | or \\n")
    ap.add_argument("--max-chars", type=int, default=8, help="Maximum characters per line when auto-wrapping")
    ap.add_argument("--preset", choices=["invader", "heart"], help="Built-in pixel art preset")
    ap.add_argument("--image", help="Path to a PNG or JPG image")
    ap.add_argument("--width", type=int, default=24, help="Target image width in columns")
    ap.add_argument("--invert", action="store_true", help="Invert brightness so dark pixels transmit RF")
    ap.add_argument("--center", type=int, default=433858000, help="Center transmit frequency in Hz")
    ap.add_argument("--step", type=int, default=None, help="Frequency spacing per column in Hz")
    ap.add_argument("--span", type=int, default=96000, help="Total RF span in Hz when --step is omitted")
    ap.add_argument("--row-ms", type=int, default=450, help="Duration per bitmap row in milliseconds")
    ap.add_argument("--power", type=lambda x: int(x, 0), default=0x34, help="CC1101 PATABLE byte such as 0x12, 0x0E, 0x1D, or 0x34")
    ap.add_argument("--repeat", type=int, default=1, help="Number of transmission passes")
    ap.add_argument("--pause", type=float, default=1.5, help="Delay between passes in seconds")
    ap.add_argument("--out", help="Optional local path to save the generated Flipper JS file without uploading")
    ap.add_argument("--no-run", action="store_true", help="Upload to Flipper Zero without executing immediately")
    args = ap.parse_args()

    if args.preset == "invader":
        bmp = INVADER
    elif args.preset == "heart":
        bmp = HEART
    elif args.image:
        bmp = image_to_bitmap(args.image, width=args.width, invert=args.invert)
    else:
        bmp = text_to_bitmap(args.text or "HELLO", max_chars=args.max_chars)

    js, used_step = generate_js(
        bmp,
        center_hz=args.center,
        step_hz=args.step,
        span_hz=args.span,
        row_ms=args.row_ms,
        pa_byte=args.power,
    )
    total_span = (len(bmp[0]) - 1) * used_step / 1000.0
    print(f"Bitmap: {len(bmp[0])}x{len(bmp)}, step {used_step} Hz, span {total_span:.1f} kHz around {args.center / 1e6:.3f} MHz")
    for row in bmp:
        print("  " + row.replace("1", "#").replace("0", " "))

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(js)
        print(f"Saved Flipper JS script to {args.out}")
        return

    upload_and_run(args.port, js, run=not args.no_run, repeat=args.repeat, pause=args.pause)


if __name__ == "__main__":
    main()
