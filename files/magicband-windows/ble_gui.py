"""Streamlit panel for a Disney MagicBand+ and a Starlight wand, broadcasting from a Windows PC.

Run from a Python environment with requirements.txt installed, in this folder:
    streamlit run ble_gui.py

Every button runs the matching command-line script (magicband.py, wand.py) in a subprocess and
shows its output, so the panel and the CLI always send identical packets.
"""
import ast
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import streamlit as st

HERE = Path(__file__).parent

# Palette names and effects are read from magicband.py so the panel and the script never drift apart.
magicband_tree = ast.parse((HERE / "magicband.py").read_text(encoding="utf-8"))
palette_names = next(
    ast.literal_eval(node.value)
    for node in magicband_tree.body
    if isinstance(node, ast.Assign) and any(getattr(target, "id", None) == "PALETTE_NAMES" for target in node.targets)
)
band_effects = next(
    ast.literal_eval(node.value)
    for node in magicband_tree.body
    if isinstance(node, ast.Assign) and any(getattr(target, "id", None) == "EFFECTS" for target in node.targets)
)
band_colors = [name for name in palette_names if name]
# Approximate RGB per palette slot, from Adafruit's PALETTE_RGB (calibrated for NeoPixels, so only
# close to the band's look). Used to match a picked color to the nearest palette slot.
slot_hex = (
    "50FFFF", "B400FF", "0000FF", "001478", "2878FF", "C850FF", "C8B4FF", "7800FF",
    "FF3CB4", "FF46AA", "FF50A0", "FF5A96", "FF6E96", "FF82A0", "FFA0AA", "FFB400",
    "FFDC00", "FF8C14", "B4FF00", "FF5A00", "FF2800", "FF0000", "3CFFFF", "28F0FF",
    "14C8FF", "00FF00", "50FF28", "FFC8B4", "FFC8B4", "000000", "FF8C3C", "FF00FF",
)


def nearest_slot(hex_color):
    """Return the palette slot (0-31) closest to hex_color ("#RRGGBB") by squared RGB distance.

    Effects and wand shares carry palette slots, not RGB, so a picked color can only be matched.
    Compares against slot_hex (Adafruit's approximations); skips unnamed slots and "random".
    """
    target = bytes.fromhex(hex_color.removeprefix("#"))
    best_slot, best_distance = None, None
    for slot, name in enumerate(palette_names):
        if not name or name == "random":
            continue
        distance = sum((a - b) ** 2 for a, b in zip(target, bytes.fromhex(slot_hex[slot])))
        if best_distance is None or distance < best_distance:
            best_slot, best_distance = slot, distance
    return best_slot

st.set_page_config(page_title="MagicBand+ & Starlight wand panel", layout="wide")
st.title("MagicBand+ & Starlight wand panel")

with st.sidebar:
    st.header("Options")
    dry_run = st.checkbox("Dry run (print packets, send nothing)")
    bt_debug = st.checkbox(
        "Bluetooth debug log",
        value=True,
        help="bleak's own log for Wand listen; band/wand broadcasts use WinRT directly and log nothing here.",
    )
    st.caption(f"Python: `{sys.executable}`")

# (script invocation, attempts) pairs chosen by whichever button was pressed this run, run in order.
jobs = []

st.caption(
    "Needs a Bluetooth adapter that really transmits (check with a phone BLE scanner) and Windows' "
    "CDPSvc stopped: while CDPSvc runs, every broadcast fails with publisher status WAITING. "
    "One broadcast reaches every MagicBand+ and Starlight wand in range, so use it at home only."
)
band_color = st.selectbox("Palette color", band_colors, index=band_colors.index("red"))
band_rgb = st.color_picker("Custom RGB (6-bit command; also reaches the wand)", "#FF8000")
col_left, col_right = st.columns(2)
always_on = col_left.checkbox("Always on (keep until next command)")
band_seconds = col_left.slider("Broadcast seconds", 1.0, 10.0, 5.0, 0.5, help="magicband.py refuses more than 10 s.")
vibration = col_right.slider("Vibration pattern (0 = none)", 0, 15, 0)
band_base = [sys.executable, str(HERE / "magicband.py"), "--seconds", str(band_seconds), "--vibration", str(vibration)]
band_base += (["--always-on"] if always_on else []) + (["--dry-run"] if dry_run else [])
b1, b2, b3 = st.columns(3)
if b1.button("Send palette color", type="primary", width="stretch"):
    jobs = [(band_base + ["color", band_color], 1)]
if b2.button("Send custom RGB", width="stretch"):
    jobs = [(band_base + ["rgb", band_rgb.removeprefix("#")], 1)]
if b3.button("Band/wand off", width="stretch"):
    jobs = [(band_base + ["off"], 1)]
st.divider()
effect_labels = {name: f"{name}  ({note})" for name, (_, note, _, _) in band_effects.items()}
band_effect = st.selectbox(
    "Effect",
    list(effect_labels),
    format_func=effect_labels.get,
    help="Replayed captures; Vibration is ignored for effects, Always on is unverified for them "
    "and refused for untested ones.",
)
# Effects with color slots get one picker per slot, preset to the capture's own colors; each
# picked color is matched to the nearest palette slot, since that is all the command can carry.
effect_hex, _, effect_slot_names, _ = band_effects[band_effect]
effect_slots = []
if effect_slot_names:
    st.caption("Effect colors (matched to the nearest palette color)")
    for column, (index, slot_name) in zip(st.columns(len(effect_slot_names)), enumerate(effect_slot_names)):
        default_slot = bytes.fromhex(effect_hex)[7 + index] & 0x1F
        picked = column.color_picker(slot_name, f"#{slot_hex[default_slot]}", key=f"{band_effect} {slot_name}")
        slot = nearest_slot(picked)
        column.caption(f"{slot:02X} {palette_names[slot]}")
        effect_slots.append(f"{slot:02X}")
if st.button("Send effect", width="stretch"):
    jobs = [(band_base + ["effect", band_effect] + (["--slots"] + effect_slots if effect_slots else []), 1)]

st.divider()
st.subheader("Wand share color")
st.caption(
    "Sends the wand's own share-color advert (not yet confirmed to change a wand from a PC). "
    "The wand uses the MagicBand+ palette slots. For an exact color on the wand, use Send custom RGB above."
)
share_color = st.color_picker("Share color (matched to the nearest palette color)", "#FF0000")
share_slot = f"{nearest_slot(share_color):02X}"
st.caption(f"Sends slot {share_slot} {palette_names[int(share_slot, 16)]}")
col_left, col_right = st.columns(2)
wand_id = col_left.text_input("Your wand ID (12 hex digits, from Wand listen)", "")
share_seconds = col_right.slider("Broadcast seconds", 1.0, 10.0, 3.0, 0.5, key="share_seconds")
if st.button("Share color", type="primary"):
    share_command = [sys.executable, str(HERE / "wand.py")] + (["--dry-run"] if dry_run else [])
    jobs = [(share_command + ["share", share_slot, "--wand-id", wand_id, "--seconds", str(share_seconds)], 1)]
st.divider()
st.subheader("Wand listen")
st.caption("Press the wand's share button during the window. Expect to catch only some presses.")
col_left, col_right = st.columns(2)
listen_seconds = col_left.slider("Listen seconds", 5, 120, 30)
passive = col_right.checkbox("Passive scan")
if st.button("Listen"):
    listen_command = [sys.executable, str(HERE / "wand.py"), "listen", "--seconds", str(listen_seconds)]
    jobs = [(listen_command + (["--passive"] if passive else []), 1)]

# Run the chosen jobs in order.
if jobs:
    output = ""
    debug_log = ""
    failed_exit = 0  # first nonzero final exit code among the jobs, 0 if all succeeded
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    if bt_debug:
        env["BLEAK_LOGGING"] = "1"  # bleak then logs at DEBUG level to stderr
    bleak_line = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} bleak")
    summary = " + ".join(f"{Path(command[1]).name} {' '.join(command[2:])}" for command, _ in jobs)
    with st.spinner(f"Running {summary} ..."):
        for command, attempts in jobs:
            script = Path(command[1]).name
            for attempt in range(1, attempts + 1):
                result = subprocess.run(
                    command, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=300
                )
                # bleak's log lines start "YYYY-MM-DD HH:MM:SS,mmm bleak..."; keep them apart from the
                # script's own stderr (error messages), which stays with the normal output.
                stderr_lines = result.stderr.splitlines(keepends=True)
                script_stderr = "".join(line for line in stderr_lines if not bleak_line.match(line))
                output += f"--- {script} attempt {attempt}/{attempts} (exit {result.returncode})\n{result.stdout}{script_stderr}"
                debug_log += f"--- {script} attempt {attempt}/{attempts}\n" + "".join(
                    line for line in stderr_lines if bleak_line.match(line)
                )
                if result.returncode == 0:
                    break
            failed_exit = failed_exit or result.returncode
    entry = (time.strftime("%H:%M:%S"), failed_exit, output, debug_log if bt_debug else "")
    st.session_state.setdefault("runs", []).insert(0, entry)

st.divider()
st.subheader("Output")
for index, (stamp, returncode, text, debug_text) in enumerate(st.session_state.get("runs", [])):
    status = "ok" if returncode == 0 else f"exit {returncode}"
    with st.expander(f"{stamp}  {status}", expanded=index == 0):
        st.code(text, language=None)
        debug_lines = debug_text.count("\n") - debug_text.count(".py attempt ")
        if debug_lines > 0:
            st.caption(f"Bluetooth debug log ({debug_lines} lines)")
            st.code(debug_text, language=None, height=300, wrap_lines=True)
