"""Set a Disney MagicBand+ color from Windows by broadcasting BLE advertisements.

The band never connects: it reacts to advertisements carrying manufacturer data under Disney's
company ID 0x0183. Payload layouts follow Adafruit's reverse-engineered magicband_protocol.py
(Adafruit_Learning_System_Guides, CLUE_BLE_Beacon_Remote, 2026):
    palette color  E1 00 E9 05 00 TT 0E CC VV   CC = (mask << 5) | palette slot, VV = B0 | vibration
    6-bit RGB      E1 00 E9 08 00 TT D2 55 RR GG BB VV   (each channel 0-63, shifted left 1)
    wake ping      CC 03 00 00 00   (sent first so the band's receiver catches the command)
TT is the timing byte: low nibble n gives about 1.5 * n + 6.5 s; bit 0x80 keeps the effect on.

Usage:
    python magicband.py color red
    python magicband.py --always-on color blue
    python magicband.py rgb FF8000              # 6-bit RGB (confirmed on a band and a Starlight wand)
    python magicband.py off
    python magicband.py effect rainbow          # an animation from EFFECTS
    python magicband.py effect dual --slots 19 01   # palette slots: green center, purple ring
    python magicband.py --dry-run color red     # print the payloads, do not broadcast
Options (--always-on, --vibration, --seconds, --dry-run) go before the command; effects ignore
--vibration because their vibration byte is part of the capture (always-on is unverified for effects).

Effects are replayed bytes: E9 0C / E9 11 captures from the emcot.world MagicBand+ wiki and
E9 06 / E9 09 layouts from Adafruit. Tested 2026-11-24 on one band and one Starlight wand.

Windows' Connected Devices Platform service (CDPSvc) holds the adapter's only advertising slot;
while it runs the broadcast stays in Waiting. Stop it first (admin): Stop-Service CDPSvc -Force.

Every MagicBand+ in radio range reacts, so use it at home, not in the parks.
"""
import argparse
import time

from winrt.windows.devices.bluetooth.advertisement import (
    BluetoothLEAdvertisementPublisher,
    BluetoothLEAdvertisementPublisherStatus,
    BluetoothLEManufacturerData,
)
from winrt.windows.storage.streams import DataWriter

DISNEY_COMPANY_ID = 0x0183
WAKE_PING = bytes.fromhex("CC03000000")
OFF_SLOT = 0x1D
MAX_BROADCAST_SECONDS = 10
# Slot order is the band's built-in palette (Adafruit PALETTE_NAMES). Slots Adafruit found to look
# identical to a neighbor or to show nothing (0x09, 0x0C, 0x17, 0x18, 0x1C, 0x1E) are left out,
# and Off (0x1D) is its own command.
PALETTE_NAMES = (
    "cyan", "purple", "blue", "midnight-blue", "blue-2", "bright-purple", "lavender", "deep-purple",
    "pink", None, "pink-3", "pink-4", None, "pink-6", "pink-7", "yellow-orange",
    "off-yellow", "yellow-orange-2", "lime", "orange", "red-orange", "red", "cyan-2", None,
    None, "green", "lime-green", "white", None, None, None, "random",
)
PALETTE = {name: slot for slot, name in enumerate(PALETTE_NAMES) if name}
# name: (payload hex, what the 2026-11-24 tests showed, slot names, slot high bits).
# Effects with slot names carry that many palette-slot bytes starting at byte 7, each written as
# high bits | slot; --slots replaces them (order as named). Dual is the sweep's E1 + timing 0F form;
# circle is the E9 12 capture whose default slots 02/04 are the blues seen on band and wand.
EFFECTS = {
    "rainbow": ("E100E90C000F0F5D465BF005323748B0", "band + wand", (), 0),
    "palette-cycle": ("E100E90C000F0FB1B9B5B1A2307B7DB0", "band + wand", (), 0),
    "lightning": ("E100E90C000F0F5D465BF00532374895", "band + wand; white blink with vibration", (), 0),
    "cross-fade": ("E100E911000F0F485958F44882D146020DD06505B0", "band + wand", (), 0),
    "dual": ("E100E906000F0F5542B0", "band + wand; center and ring colors", ("center", "ring"), 0x40),
    "five-color": ("E100E909000E0FB5B9A2AFBBB0", "band; wand shows only two of the colors",
                   ("top left", "bottom left", "bottom right", "top right", "center"), 0xA0),
    "circle": ("E200E91200030FA2A2A4A4A230D037F4D2460064FCB0", "band + wand; circling colors",
               ("color 1", "color 2", "color 3", "color 4", "color 5"), 0xA0),
    # The rest of the emcot wiki's captures, as broadcast in the 2026-11-24 12:35 sweep (#01-#28);
    # not yet reported. "direct" = park form without the E1 00 wrapper. #05, #10 and #23 had the
    # always-on bit set in the capture; it is cleared here.
    "e907-a": ("E200E90700220F434341B0", "untested, sweep #01; crafted from the wiki layout", (), 0),
    "e907-b": ("E200E90700220F444441B0", "untested, sweep #02; crafted from the wiki layout", (), 0),
    "e90b-direct": ("E90B0B0F0F5C5D48A5D1453205", "untested, sweep #03; circle animation", (), 0),
    "e90b-wrapped": ("E100E90B0B0F0F5C5D48A5D1453205", "untested, sweep #04; circle animation", (), 0),
    "orange-blink": ("E100E90C006F0F4F4F5BF0FB14374895", "untested, sweep #05", (), 0),
    "e90e-1": ("E100E90E00010FBDA0A0BDA059070048AEB5", "untested, sweep #06", (), 0),
    "e90e-2": ("E100E90E00020FBCA0BCA0BC5917FB48AEBB", "untested, sweep #07", (), 0),
    "e90e-3": ("E100E90E00110FBCA7B9A7B959190248AEB0", "untested, sweep #08", (), 0),
    "e90e-4": ("E100E90E00150FBBBBBBBBBB59190248AEB0", "untested, sweep #09", (), 0),
    "e90e-5": ("E100E90E00030FB5B9B2ADB659190B48AEB0", "untested, sweep #10", (), 0),
    "e90f-1": ("E100E90F00110F4F425807488DD2462A0717B8", "untested, sweep #11", (), 0),
    "e90f-2": ("E100E90F002A0F46435812488DD246021200B0", "untested, sweep #12", (), 0),
    "e910-direct": ("E910000F0F545D58F44882D146090AD065282102", "untested, sweep #13; alternating colors?", (), 0),
    "e910-wrapped": ("E100E91000134897D00EA0D146060F30D04E07B0", "untested, sweep #14", (), 0),
    "cross-fade-2": ("E100E911006F0F564858F44882D1460208D06500B0", "untested, sweep #15", (), 0),
    "cross-fade-3": ("E200E911004F0F444F58F44882D1460607D06543B0", "untested, sweep #16; vibration 3", (), 0),
    "cross-fade-4": ("E200E911004F0F4F5558F44882D146022AD06501B0", "untested, sweep #17; vibration 1", (), 0),
    "cross-fade-5": ("E100E91100010F5A475BF03134374894D13D0507B0", "untested, sweep #18", (), 0),
    "cross-fade-6": ("E100E91100070F555D58F44882D1460508D06500B0", "untested, sweep #19", (), 0),
    "cross-fade-7": ("E100E91100440F514258F44882D146050FD06500B0", "untested, sweep #20", (), 0),
    "e912-direct": ("E91200010FBCBDBDBDBD30D037F4D2460000FCBB", "untested, sweep #21; circle", (), 0),
    "circle-vibration": ("E100E91200012904020211114896D00EFFD1460707B0", "untested, sweep #22", (), 0),
    "e913-direct": ("E91300360F404458F44882D06519D146060A307BFF", "untested, sweep #23", (), 0),
    "e913-1": ("E100E9130002D037F0D23D0505000EFA8983510EE7A0B0", "untested, sweep #24", (), 0),
    "e913-2": ("E200E91300650FBDB5BCB5BC7AEC5C0A2915291548ABB0", "untested, sweep #25", (), 0),
    "e914-1": ("E100E914000CD037F0D23D050C0C0EEC8983510EEE0C3DB0", "untested, sweep #26", (), 0),
    "e914-2": ("E200E914002CD037F0D23D0212000EEA8983510EE30C1EB0", "untested, sweep #27", (), 0),
    "e914-3": ("E200E91400420F555B58F44882D0651BD1462A02307B5DB0", "untested, sweep #28", (), 0),
}

parser = argparse.ArgumentParser(description="Set a MagicBand+ color over BLE broadcast.")
parser.add_argument("--always-on", action="store_true",
                    help="keep the color until the next command or off (unverified for colors)")
parser.add_argument("--vibration", type=int, default=0, help="vibration pattern 0-15 (default 0 = none)")
parser.add_argument("--seconds", type=float, default=1.5,
                    help=f"how long to broadcast the command (at most {MAX_BROADCAST_SECONDS})")
parser.add_argument("--dry-run", action="store_true", help="print the payloads without broadcasting")
commands = parser.add_subparsers(dest="command", required=True)
color_cmd = commands.add_parser("color", help="a color from the band's palette")
color_cmd.add_argument("name", choices=sorted(PALETTE), help="palette color name")
rgb_cmd = commands.add_parser("rgb", help="any color as hex RRGGBB, reduced to 6 bits per channel")
rgb_cmd.add_argument("rgb", help="hex color RRGGBB, e.g. FF8000")
commands.add_parser("off", help="turn the band's lights off")
effect_cmd = commands.add_parser("effect", help="a fixed animation (replayed capture)")
effect_cmd.add_argument("name", choices=list(EFFECTS),
                        help="; ".join(f"{name}: {note}" for name, (_, note, _, _) in EFFECTS.items()))
effect_cmd.add_argument("--slots", nargs="+", metavar="XX",
                        help="palette slots in hex (00-1F) for dual (2), five-color (5) or circle (5)")
args = parser.parse_args()
if not 0 <= args.vibration <= 15:
    parser.error(f"vibration must be 0-15, got {args.vibration}")
# Hard cap on air time: every command seen working took effect within a 3-5 s broadcast.
if not 0 < args.seconds <= MAX_BROADCAST_SECONDS:
    parser.error(f"--seconds must be above 0 and at most {MAX_BROADCAST_SECONDS}, got {args.seconds}")

# Build the command payload. Timings are Adafruit's defaults: 0x09 (about 20 s) for palette
# colors, 0x0E (about 27 s) for 6-bit RGB.
always_on_bit = 0x80 if args.always_on else 0x00
vibration_byte = 0xB0 | args.vibration
if args.command == "rgb":
    rgb = args.rgb.removeprefix("#").upper()
    try:
        channels = bytes.fromhex(rgb) if len(rgb) == 6 else b""
    except ValueError:
        channels = b""
    if len(channels) != 3:
        parser.error(f"color must be 6 hex digits RRGGBB, got {args.rgb!r}")
    # 8-bit to 6-bit per channel, then shifted left one bit as the band expects.
    six_bit = bytes(((value >> 2) & 0x3F) << 1 for value in channels)
    payload = bytes((0xE1, 0x00, 0xE9, 0x08, 0x00, always_on_bit | 0x0E, 0xD2, 0x55)) + six_bit + bytes((vibration_byte,))
elif args.command == "effect":
    effect_hex, effect_note, slot_names, high_bits = EFFECTS[args.name]
    # Untested captures may only run their own short timing on the owner's collectible band.
    if effect_note.startswith("untested") and args.always_on:
        parser.error(f"{args.name} is untested ({effect_note}); --always-on is not allowed for it")
    effect = bytearray.fromhex(effect_hex)
    if args.slots:
        if len(args.slots) != len(slot_names):
            parser.error(f"{args.name} takes {len(slot_names)} slots ({', '.join(slot_names) or 'none'}), "
                         f"got {len(args.slots)}")
        try:
            slots = [int(slot, 16) for slot in args.slots]
        except ValueError:
            slots = [-1]
        if not all(0 <= slot <= 0x1F for slot in slots):
            parser.error(f"slots must be hex 00-1F, got {' '.join(args.slots)}")
        effect[7:7 + len(slots)] = bytes(high_bits | slot for slot in slots)
    # Byte 5 is the timing byte in every E1/E2-wrapped effect; bit 7 keeps the effect on. Direct
    # (unwrapped) park forms lay their bytes out differently, so they are left as captured.
    if effect[0] in (0xE1, 0xE2):
        effect[5] |= always_on_bit
    payload = bytes(effect)
else:
    slot = OFF_SLOT if args.command == "off" else PALETTE[args.name]
    payload = bytes((0xE1, 0x00, 0xE9, 0x05, 0x00, always_on_bit | 0x09, 0x0E, slot & 0x1F, vibration_byte))

# Off goes out alone so it cancels at once; everything else is preceded by a 0.5 s wake ping.
steps = [(payload, args.seconds)] if args.command == "off" else [(WAKE_PING, 0.5), (payload, args.seconds)]
for step_payload, _ in steps:
    print(f"payload: {step_payload.hex().upper()}")
if args.dry_run:
    raise SystemExit(0)

# One publisher per step: WinRT does not allow changing an advertisement while it is on air.
for step_payload, seconds in steps:
    writer = DataWriter()
    writer.write_bytes(step_payload)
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
        raise SystemExit(f"Windows did not start the broadcast (publisher status {status!r}). "
                         "Is Bluetooth on, and is CDPSvc stopped (it holds the advertising slot)?")
    time.sleep(seconds)
    publisher.stop()
print("broadcast done")
