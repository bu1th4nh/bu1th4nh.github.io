"""Starlight wand from Windows: send the wand's share-color broadcast, or listen for Disney adverts.

When the wand's share button is pressed it broadcasts manufacturer data under Disney's company
ID 0x0183 (captured 2026-11-24 with nRF Connect and bleak):
    CF 0B 00 C4 20 22 | II II II II II II | CC
    fixed header      | 6-byte wand ID    | color byte
The ID stayed identical across every capture of one wand, so it looks fixed per wand (inference
from 3 captures; others describe these bytes as a rolling code). The color byte is a MagicBand+
palette slot (see PALETTE_NAMES in magicband.py): red = 15 and green = 19 on my wand, matching the
band palette. Also seen: 1C, 04. Get your own wand's ID with "listen" while pressing its share
button. Sending the share advert from a PC is not yet confirmed to change a wand; the band
commands in magicband.py do reach the wand.

Usage:
    python wand.py listen --seconds 60             # press the wand's share button; note its ID
    python wand.py share 15 --wand-id 0123456789AB # color byte 0x15 for 3 s
    python wand.py --dry-run share 15 --wand-id 0123456789AB   # print the payload only
Options before the command: --dry-run.

Every wand and band in radio range may react to a broadcast, so use it at home, not in the parks.
The PC hears only a fraction of adverts (low Windows scan duty), so listen catches some casts, not all.
"""
import argparse
import asyncio
import time

from bleak import BleakScanner
from winrt.windows.devices.bluetooth.advertisement import (
    BluetoothLEAdvertisementPublisher,
    BluetoothLEAdvertisementPublisherStatus,
    BluetoothLEManufacturerData,
)
from winrt.windows.storage.streams import DataWriter

DISNEY_COMPANY_ID = 0x0183
SHARE_HEADER = "CF0B00C42022"

parser = argparse.ArgumentParser(description="Starlight wand share-color broadcast and listener.")
parser.add_argument("--dry-run", action="store_true", help="print the share payload without broadcasting")
commands = parser.add_subparsers(dest="command", required=True)
share_cmd = commands.add_parser("share", help="broadcast the share-color advert")
share_cmd.add_argument("color", help="color byte as 2 hex digits, e.g. 15")
share_cmd.add_argument("--wand-id", required=True, help="your wand's 12-hex-digit ID (see listen)")
share_cmd.add_argument("--seconds", type=float, default=3.0, help="how long to broadcast (default 3)")
listen_cmd = commands.add_parser("listen", help="print 0x0183 adverts heard")
listen_cmd.add_argument("--seconds", type=float, default=60.0, help="how long to listen (default 60)")
listen_cmd.add_argument("--passive", action="store_true", help="passive scan instead of active")
args = parser.parse_args()
# Same air-time cap as magicband.py: every command seen working took effect within 3-5 s.
if args.command == "share" and not 0 < args.seconds <= 10:
    parser.error(f"--seconds must be above 0 and at most 10, got {args.seconds}")

if args.command == "share":
    color = args.color.removeprefix("0x").upper()
    wand_id = args.wand_id.upper()
    try:
        payload = bytes.fromhex(SHARE_HEADER + wand_id + color)
    except ValueError:
        payload = b""
    if len(color) != 2 or len(wand_id) != 12 or len(payload) != 13:
        parser.error(f"need a 2-hex-digit color and a 12-hex-digit wand ID, got {args.color!r} / {args.wand_id!r}")
    print(f"payload: {payload.hex().upper()} for {args.seconds:g} s")
    if args.dry_run:
        raise SystemExit(0)

    writer = DataWriter()
    writer.write_bytes(payload)
    manufacturer_data = BluetoothLEManufacturerData()
    manufacturer_data.company_id = DISNEY_COMPANY_ID
    manufacturer_data.data = writer.detach_buffer()
    publisher = BluetoothLEAdvertisementPublisher()
    publisher.advertisement.manufacturer_data.append(manufacturer_data)
    publisher.start()
    # A healthy adapter reaches Started within a few hundred ms; a stuck one stays in Waiting.
    deadline = time.monotonic() + 2.0
    while publisher.status != BluetoothLEAdvertisementPublisherStatus.STARTED and time.monotonic() < deadline:
        time.sleep(0.05)
    if publisher.status != BluetoothLEAdvertisementPublisherStatus.STARTED:
        status = publisher.status
        publisher.stop()
        raise SystemExit(f"Windows did not start the broadcast (publisher status {status!r}).")
    time.sleep(args.seconds)
    publisher.stop()
    print("broadcast done")
    raise SystemExit(0)

# Listen: bleak's discovered table keeps only the latest advert per address, so poll it often;
# each wand press arrives from a fresh random address, so every press gets its own entry.
loop = asyncio.new_event_loop()
scanner = BleakScanner(scanning_mode="passive" if args.passive else "active")
loop.run_until_complete(scanner.start())
print(f"listening {args.seconds:g} s for company 0x0183 ...", flush=True)
seen = set()
start = time.monotonic()
try:
    while time.monotonic() - start < args.seconds:
        loop.run_until_complete(asyncio.sleep(0.1))
        for address, (_, adv) in scanner.discovered_devices_and_advertisement_data.items():
            data = adv.manufacturer_data.get(DISNEY_COMPANY_ID)
            if data is None or (address, data) in seen:
                continue
            seen.add((address, data))
            hex_data = data.hex().upper()
            if hex_data.startswith(SHARE_HEADER) and len(data) == 13:
                label = f"wand share: id {hex_data[12:24]} color {hex_data[24:26]}"
            else:
                label = "other 0x0183 advert"
            print(f"{time.monotonic() - start:6.1f}s {address} rssi {adv.rssi:>4} {hex_data}  ({label})", flush=True)
finally:
    loop.run_until_complete(scanner.stop())
    loop.close()
print(f"done: {len(seen)} distinct 0x0183 adverts")
