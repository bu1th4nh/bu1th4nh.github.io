# MagicBand+ and Starlight wand from a Windows PC

Small Python scripts and a Streamlit panel that make a Disney MagicBand+ (and a Starlight Bubble
Wand, which follows the same commands) change color, vibrate and play effects, using only a
Windows PC's own Bluetooth. No ESP32, no Flipper, no phone app.

Write-up: [Bibbidi-Bobbidi-Broadcast](https://bu1th4nh.github.io/tinkering/magicband-starlight-wand-from-windows/) on my blog.

## Files

| File | What it does |
|---|---|
| `magicband.py` | Broadcasts band commands: palette colors, 6-bit RGB, vibration, off, and effects (`effect NAME`, some with `--slots`). |
| `wand.py` | Listens for Disney `0x0183` adverts (e.g. the wand's share button), or sends the wand's share-color advert (unconfirmed from a PC). |
| `ble_gui.py` | Streamlit panel; every button runs one of the two scripts above. |

## Setup

1. Windows 10/11 and Python 3.11+. `pip install -r requirements.txt`
2. Make sure your adapter really transmits. Run a broadcast and watch for it with a BLE scanner on a phone or tablet (e.g. nRF Connect, filters off). A USB dongle I tried reported "Started" but never put anything on air; the laptop's built-in Realtek adapter worked.
3. If broadcasts fail with publisher status `WAITING`, Windows' Connected Devices Platform service is holding the adapter's only advertising slot. Stop it from an admin PowerShell:
   `Stop-Service CDPSvc -Force` (optionally `sc.exe config CDPSvc start= demand` so it stays off after sign-in; undo with `start= delayed-auto`). Phone Link and Nearby Share stop working while it is off.

## Use

```
python magicband.py --dry-run color red       # print the bytes only
python magicband.py --seconds 3 color red
python magicband.py --seconds 3 rgb FF1493
python magicband.py --seconds 3 --vibration 4 color green
python magicband.py --seconds 3 effect rainbow
python magicband.py --seconds 3 effect dual --slots 19 01
python magicband.py off
streamlit run ble_gui.py
```

Effects marked "untested" in `magicband.py` are replayed park-show captures from the EMCOT wiki that
I have not confirmed on a band.

## Safety

- Broadcast only: nothing here connects to the band.
- Broadcasts are capped at 10 s, and `--always-on` is refused for untested effects.
- Every band and wand in radio range reacts. Use this at home on your own devices, never in the parks.

## Credits

Protocol notes: the [EMCOT MagicBand+ Bluetooth Codes wiki](https://emcot.world/Disney_MagicBand+_Bluetooth_Codes)
and Adafruit's [BLE Beacon NeoPixels](https://learn.adafruit.com/ble-beacon-neopixels) guide.
The code was written with help from an AI coding assistant (Claude Code); testing on the real band and wand was done by hand.

Not affiliated with or endorsed by Disney.

## License

MIT, see [LICENSE](LICENSE). The palette names and approximate palette RGB values come from
Adafruit's MIT-licensed `magicband_protocol.py`.
