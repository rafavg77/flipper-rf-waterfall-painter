# Flipper Zero External CC1101 RF Waterfall Painter

Draw pixel art, custom images, and multi-line text directly onto a live SDR waterfall display in the 433 MHz ISM band using a Flipper Zero with an external Texas Instruments CC1101 SPI transceiver module.

No custom `.fap` compilation is required. A Python host script converts text or images into Flipper JavaScript that talks directly to the external CC1101 over SPI, configures an unmodulated continuous wave carrier, and hops rapidly across frequency columns to paint each row over the air.

## Purpose

This project exists to spread a friend's legendary inside joke, `"te voy a escalar"`, across every available electronic medium and license-free radio frequency band. What started on an ESP32 display now travels over the air on the 433 MHz ISM band, with zero amateur radio license required and full compliance with low-power benchtop RF experimentation.

## Live Captures

### Multi-line text captured live in GQRX with an RTL-SDR

![Multi-line RF text captured live in GQRX](assets/gqrx-text-demo.jpg)

### Pixel art Space Invader captured over the air with an RTL-SDR

![Space Invader pixel art captured via RTL-SDR](assets/rtlsdr-invader-demo.png)

## Hardware and Dongles

| Component | Role | Details |
| :--- | :--- | :--- |
| Flipper Zero | Controller and SPI host | Any firmware that exposes the built-in JavaScript `spi` module over CLI on `/dev/ttyACM*` at 230400 baud |
| External TI CC1101 GPIO Dongle | Sub-GHz RF transmitter | Connected to the Flipper external SPI header on the 3.3V rail, verified at silicon level with `PARTNUM = 0x00` and `VERSION = 0x14`, equipped with an external SMA antenna tuned for 433 MHz |
| RTL-SDR Receiver | RF spectrum receiver | RTL2832U with R820T or R820T2 tuner connected via USB for live visualization in GQRX or headless IQ capture via `rtl_sdr` |

## Software Requirements

- Linux host with Python 3.10 or newer
- Python packages listed in `requirements.txt`: `pyserial`, `Pillow`, and `numpy`
- GQRX for live waterfall viewing, or `rtl-sdr` CLI tools for headless IQ capture and PNG rendering
- User permission to access the Flipper USB serial port, typically via the `uucp` or `dialout` group

Install Python dependencies:

```bash
pip install -r requirements.txt
```

## How It Works

### 1. Direct CC1101 SPI Register Control

Standard Flipper Sub-GHz `.sub` playback targets a single fixed frequency per file. To draw two-dimensional shapes on a spectrogram, the generated Flipper JavaScript drives the external CC1101 directly through `require("spi")`:

1. Resets the chip with strobe `SRES` at `0x30`.
2. Configures ASK/OOK modulation via `MDMCFG2 = 0x30`, asynchronous infinite TX via `PKTCTRL0 = 0x32`, and `FREND0 = 0x10` so `PA_POWER` stays locked to `PATABLE[0]`. This produces a clean unmodulated CW carrier with minimal sidebands.
3. Sets output power in `PATABLE[0]` to a low lab-safe level such as `0x34` for `-10 dBm` or `0x0E` for `-20 dBm`.
4. Runs a single manual synthesizer calibration `SCAL` at `0x33` on the center frequency. Because the entire image spans only 90 to 190 kHz, the VCO stays locked across all columns without recalibrating on every hop.

### 2. Frequency Math and Symmetric Pulsing

With a 26 MHz CC1101 reference crystal, the 24-bit frequency word is:

```text
FREQ = round(frequency_hz * 65536 / 26000000)
```

For each bitmap row, transmitted from bottom to top so it reads right-side up as the SDR waterfall scrolls downward:

1. The script writes `FREQ2`, `FREQ1`, and `FREQ0` in a single SPI burst to `0x4D`.
2. It pulses `STX` at `0x35` followed immediately by `SIDLE` at `0x36`. Keeping turn-off symmetric after every hop prevents the final column in a row from glowing brighter than the rest.
3. Each row repeats rapidly for `row_ms` milliseconds so every active column lights up across multiple FFT frames.
4. At the end of the image, the script issues `SIDLE` at `0x36` and `SPWD` at `0x39` to put the transceiver back to sleep cleanly.

### 3. Avoiding the SDR DC Spike

RTL-SDR receivers often exhibit a vertical DC spike at the exact hardware center frequency. By default, `src/paint_rf.py` centers transmissions at `433.858 MHz` with a `96 kHz` span from `433.810 MHz` to `433.906 MHz`, sitting cleanly to the left of a `433.920 MHz` SDR tune point.

## GQRX Settings and the FFT Overlap Discovery

The most important setting for crisp live rendering in GQRX is **FFT Overlap**.

At `2.4 MSPS` with `FFT Size = 2048` and `30 fps`, each FFT window lasts only `0.85 ms` out of every `33.3 ms` frame. GQRX runs at `Overlap: 0%` and discards over 97% of the RF timeline, catching only one or two scattered dots per row.

Switching to a larger FFT window eliminates blind time completely:

1. **Hardware frequency:** `433.920 MHz`
2. **LNA gain:** `10 dB` to `15 dB` to avoid saturating the ADC at close range
3. **FFT Size:** `131072` at `30 fps` gives a `54.6 ms` window and `Overlap: 40%`, capturing every active pixel in every row simultaneously
4. **WF Mode:** `Max`
5. **WF Span:** `Auto` for short icons, or `20s` to `30s` for multi-line messages
6. **Freq Zoom:** `6x` to `8x`, then click **Demod** while tuned near `433.85 MHz` to center the drawing across the screen
7. **WF dB:** Move the left handle just above the noise floor so the background turns dark blue, and bring the right handle inward until the pixels glow bright yellow

## Usage

All host-side generators live under `src/`.

### Paint multi-line text

Long strings automatically wrap across centered lines and fit inside the configured RF span. You can also force manual line breaks with `|` or `\n`.

```bash
python3 src/paint_rf.py --text "TE VOY A|ESCALAR" --center 433858000 --span 96000 --row-ms 500 --repeat 2
```

### Paint built-in pixel art presets

```bash
# Space Invader
python3 src/paint_rf.py --preset invader --center 433858000 --step 9000 --row-ms 600 --repeat 2

# Heart
python3 src/paint_rf.py --preset heart --center 433858000 --step 9000 --row-ms 600 --repeat 2
```

### Paint a custom PNG or JPG image

Use `--invert` when converting dark artwork on a white background so the dark strokes transmit RF.

```bash
python3 src/paint_rf.py --image logo.png --width 20 --invert --center 433858000 --span 96000 --row-ms 500
```

### Export standalone Flipper JavaScript without a connected device

```bash
python3 src/paint_rf.py --preset invader --out examples/invader_waterfall.js
```

Ready-to-run standalone scripts are also included in `examples/`. Copy any `.js` file from `examples/` to `/ext/apps/Scripts/` on the Flipper SD card and run it directly from **Apps -> Scripts** with no computer attached.

### Headless RTL-SDR capture to PNG

If GQRX is closed, `src/capture_waterfall.py` records raw IQ with `rtl_sdr`, triggers the script on the Flipper Zero, and renders a PNG waterfall image directly:

```bash
python3 src/capture_waterfall.py --port /dev/ttyACM0 --sdr-freq 433920000 --out captured_waterfall.png
```

## Hardware Verification and Troubleshooting

### Verify the external CC1101 over SPI

Before transmitting, you can confirm the external CC1101 responds on SPI by reading `PARTNUM` at `0xF0` and `VERSION` at `0xF1` from Flipper JavaScript. A genuine TI CC1101 returns `0x00` and `0x14`, and `require("subghz").isExternal()` returns `true` on the 3.3V rail without enabling 5V OTG.

### Common issues

- **Nothing appears on GQRX:** Make sure the Flipper screen is awake so USB CDC `/dev/ttyACM0` is active, confirm GQRX DSP is playing, and click **Reset** under `Freq Zoom` to verify the active frequency band is inside the visible viewport.
- **Horizontal smearing or noisy background:** Lower the RTL-SDR LNA gain and reduce TX power with `--power 0x0E` for `-20 dBm` or `--power 0x12` for `-30 dBm`.
- **Scattered dots instead of solid rows:** Increase GQRX `FFT Size` to `131072` or `262144` so `Overlap` rises above `0%`.

## Repository Structure

```text
.
├── assets/
│   ├── gqrx-text-demo.jpg
│   └── rtlsdr-invader-demo.png
├── examples/
│   ├── heart_waterfall.js
│   ├── invader_waterfall.js
│   └── te_voy_a_escalar.js
├── src/
│   ├── capture_waterfall.py
│   └── paint_rf.py
├── LICENSE
├── README.md
└── requirements.txt
```

## RF Safety and Regulatory Notice

This project is intended strictly for educational RF experimentation at very low transmit power in license-free ISM bands such as 433.92 MHz on a local benchtop. Never transmit without a properly connected antenna, never transmit on licensed amateur, aviation, public safety, or satellite frequencies, and always verify compliance with local radio spectrum regulations in your jurisdiction.

## License

MIT
