# Bambu P1S Hacking

This is a collection of files/resources to investigate the firmware on the Bambu Labs P1S.

## Scan

The AP Board, which contains the ESP32-S3 SOC has been X-ray scanned and can be found in [AP-board-esp32-scan.webp](./AP-board-esp32-scan.webp)

![AP-board-esp32-scan.webp](./AP-board-esp32-scan.webp)

Note that this scan is mirrored (flipped vertically) relative to the view used for the [PCB traces](#pcb-traces) below. Flip it before overlaying a pinout.

## Firmware

The board I used to dump the firmware seems to have a flaky flash chip. Each read would have a few different bits flipped. To rectify this i took 20+ dumps and used [bin-voter](https://github.com/lanrat/bin-voter) to generate a corrected [flash_dump.bin](./flash_dump.bin).

The dump is close to correct but not perfect: two single-bit errors are still visible in otherwise erased areas, at `0x211653` (`0x7f`) and `0x9a0d33` (`0xfe`). Errors like these inside the encrypted regions would not be detectable.

The flash does not have the normal ESP32 layout and the main firmware is encrypted. There is no image header anywhere, and no 16-byte block repeats inside any app slot, which fits ESP32-S3 XTS flash encryption. The partition table is encrypted too, and sits at `0x10000` instead of the default `0x8000`.

The entropy for the dumped firmware can be found in [flash_entropy.png](./flash_entropy.png).

![flash_entropy.png](./flash_entropy.png)

### Flash layout

Since the partition table is encrypted, this layout is inferred from block patterns and structure headers. Only the SPIFFS offset and size are certain.

| Offset | Size | Contents |
|---|---|---|
| `0x000000` | `0xb000` | Bootloader (encrypted) |
| `0x010000` | `0xc00` | Partition table (encrypted). `0xc00` is exactly the ESP-IDF table length. |
| `0x012000` | 3 pages used | NVS, with encrypted entries |
| `0x01a000` | `0x2000` | OTA data: two 32-byte records, one per sector |
| `0x020000` | `0x280000` slot, `0x1b1000` used | App slot 1 (encrypted) |
| `0x2a0000` | `0x280000` slot, `0x241000` used | App slot 2 (encrypted) |
| `0x520000` | `0x280000` slot, `0x261000` used | App slot 3 (encrypted) |
| `0x7a0000` | `0x1000` | Fully random page, possibly the NVS key partition |
| `0x7b0000`, `0x7c0000`, `0x7d0000` | `0x10000` each (the last possibly `0x18000`) | Three more NVS partitions |
| `0x7e8000` | `0x200000` | Unidentified: a few encrypted blobs (the largest about 316 KB), mostly erased |
| `0x9e8000` | `0x600000` | SPIFFS, plaintext |
| `0xfe8000` | `0x18000` | Erased |

Other observations:

- Secure Boot V2 is probably enabled. All three app images are a multiple of 64 KB plus exactly 4 KB, which is the shape of a padded image with an appended signature block. The relocated partition table fits that too.
- The NVS partitions share one encryption key. The NVS at `0x12000` and the one at `0x7d0000` have 13 byte-identical encrypted entries at the same offsets, which only happens with the same key and the same plaintext.

### SPIFFS

The only plaintext in the dump is a 6 MB SPIFFS at `0x9e8000` (256-byte pages, 4 KB blocks). The per-block magic values match a 1536-block volume exactly.

The medium-entropy plateau in the entropy plot from about 10.4 MB to 15.2 MB is part of this filesystem, not a separate partition. It is 514 deleted factory test files (`/spiffs_aging_test_1.bin` to `_514.bin`, 8 KB each, filled with a counting pattern) that were never overwritten.

Live files:

| File | Contents |
|---|---|
| `/auto_cali.gcode` | The calibration G-code |
| `/user_setting.json` | Printer settings and per-slot K values |
| `/cali_0_2`, `/cali_0_4`, `/cali_0_6`, `/cali_0_8` | Nozzle diameter calibration entries |
| `/tracker.bbl` | Filament tracker with filament type names |
| `/save.txt` | The current or last print job path |
| `/camera.cfg`, `/guide.txt` | Small binary config files |
| `/user_avatar.png` | 63x63 PNG |

Deleted pages still hold hundreds of old revisions of `tracker.bbl`, `save.txt` and `user_setting.json`, plus 75 distinct `/sdcard/...` print job paths. Note that this is the printer's print history.

### Analysis script

[analyze_flash.py](./analyze_flash.py) reproduces the above. It only needs Python 3.

```bash
./analyze_flash.py map
```

```bash
./analyze_flash.py spiffs -o spiffs_out
```

`map` prints the block map, the NVS page headers and the stray bits. `spiffs` lists live and deleted files, and extracts the live ones with `-o`.

## PCB Traces

I have started the process of tracing out important signals such as UART on the PCB. A preview can be found in [pcb_traces_wip.png](pcb_traces_wip.png).

The more detailed version is in [pcb.xcf.gz](pcb.xcf.gz).

The pinout overlay in the trace image is in the correct orientation: in the X-ray the RF chain enters at the pin 1 (LNA_IN) corner, and the crystal traces land on the XTAL_P/XTAL_N pins of the adjacent side.

So far it seems that the unused connector directly behind the ESP32 is for UART. It has UART0 RX/TX/Gnd, and some other TBD connectors.

Next is to find the right pins and voltage to externally power this board and watch for UART messages.

![PCB Traces](pcb_traces_wip.png)
