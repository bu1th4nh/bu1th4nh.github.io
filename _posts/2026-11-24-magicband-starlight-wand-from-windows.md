---
layout: single
title: "Bibbidi-Bobbidi-Broadcast: Controlling a MagicBand+ and a Starlight Wand from My Windows PC"
date: 2026-11-24
excerpt: "No ESP32, no Flipper, no phone app. Just a Windows laptop, Python, and one hidden Windows service that refused to let go of the Bluetooth radio."
categories:
  - Tinkering
tags:
  - Bluetooth LE
  - MagicBand+
  - Starlight
  - Windows
  - Python
  - Disney
---

Well, it started with a MagicBand already loaded up with Shortcut to access Google Map, a Starlight wand, and a Cast Member's cart.

Back in January at Magic Kingdom, I turned every Starlight wand on a merch cart red, while mine picked up a new color from hers. "You got me," the Cast Member said. Months later, a chat with Belle about inventions drifted, as my chats tend to do, from bubble wands to the Starlight wand and its BLE-powered spellcasting. And ever since then, one question had been living rent-free in my head:

If a wand can cast a color to another wand over Bluetooth... why can't my laptop? And, conveniently, while waiting for my coding agent to finish its task, I opened Claude Code, and gathered everything together, along with an RGB LED strip on my table. 

So, yeah, this is the story of how I got my Cinderella 75th Anniversary MagicBand+ and my Starlight Bubble Wand to take orders from my Windows PC. No microcontroller, no Flipper Zero, no phone app. Just software.

<!-- PHOTO 1 (hero): the band and the wand next to the laptop. Replace this comment with: -->
![Let's put you guys to the test](/images/blog/magicband-windows/photo-1.jpg)


## First things first: credit where it's due

I did not discover the MagicBand+ language. That honor goes to the community over at the [EMCOT MagicBand+ Bluetooth Codes wiki](https://emcot.world/Disney_MagicBand+_Bluetooth_Codes), and to Adafruit's [BLE Beacon NeoPixels guide](https://learn.adafruit.com/ble-beacon-neopixels), which turned those notes into a clean, readable protocol file.

People have already built great remotes on top of that work: ESP32 controllers like [abramsimon/magicband-controller](https://github.com/abramsimon/magicband-controller) and [Shoopity's broadcaster and listener](https://github.com/Shoopity/esp32_magicband_broadcaster-and-listener), a [Flipper Zero app](https://github.com/Haw8411/magic-band-plus-lights), and an Android app, [GlowQuest Band Lab](https://github.com/dailypush/GlowQuest-BandLab).

What I couldn't find anywhere was the version I wanted: an ordinary Windows computer, using the Bluetooth it already has, controlling both the band and the wand. Every project I found used an extra board, a Flipper, or a phone. And for the wand, I found nobody controlling it from software at all, only listening to it.

So that became the mission.

## How the magic actually works

Here's the trick that makes this possible: the band never connects to anything.

During a parade or a nighttime show, Disney doesn't pair with thousands of MagicBands one by one. Instead, the show broadcasts tiny Bluetooth Low Energy advertisements, the same kind of packet your earbuds use to say "hey, I'm here." Each packet carries a few bytes of manufacturer data under Disney's Bluetooth company ID, `0x0183`, and every band in range reads it and lights up accordingly.

A command looks something like this:

```
CC 03 00 00 00                 <- a short "ping" first, to wake the band up
E1 00 E9 05 00 09 0E 15 B0     <- show palette color 0x15 (red), no vibration
```

Change one byte and you get a different color. Change another and the band buzzes. Swap the function code and you get a rainbow, a cross-fade, or a little circling animation. It's basically a Fairy Godmother spell, just written in hexadecimal.

Since all of this is broadcast-only, my laptop only needs to do one thing: shout the right bytes into the air. Windows even has an official API for that, `BluetoothLEAdvertisementPublisher`, which Python can reach through the `winrt` packages:

```python
manufacturer_data = BluetoothLEManufacturerData()
manufacturer_data.company_id = 0x0183
manufacturer_data.data = payload_buffer       # the command bytes
publisher = BluetoothLEAdvertisementPublisher()
publisher.advertisement.manufacturer_data.append(manufacturer_data)
publisher.start()
```

Easy, right?

Well...

## The part where nothing worked

My laptop's built-in Realtek Bluetooth had been flaky for a while, so I bought a shiny new USB Bluetooth 6.0 dongle. Windows happily reported my broadcast as **Started**. The band, on the other hand, did absolutely nothing.

Now, here's a lesson: never trust a status flag you can't see. So I pulled out my iPad, opened nRF Connect, turned every filter off, and watched for my packets while the laptop was "broadcasting."

Nothing. Not in 20 seconds, not after minutes of broadcasting. Not on the vendor driver, not even after switching the dongle to Microsoft's generic driver.

The dongle could *hear* just fine. It picked up my band, my wand, and my desk. It just never actually said anything, while Windows swore it was talking. Pretty much like a Cast Member nodding along to your question without ever answering it.

Then, after a restart, it got worse: the broadcast refused to even start. Status: **Waiting**. Forever.

## The culprit: CDPSvc

"Waiting" in this API means the radio has no free slot for your advertisement. And my dongle, like a lot of Bluetooth hardware, only has one.

So who was sitting in my seat?

I went down the list of Windows features that might quietly use Bluetooth in the background. Killing the cross-device "Resume" process didn't help. Stopping the per-user Connected Devices Platform service didn't help either. But the moment I stopped the system-wide **Connected Devices Platform Service (`CDPSvc`)**, the one behind Phone Link and "Share across devices," the status flipped straight to **Started**. And I don't need it anyway.

That fixed the "Waiting" problem. But the dongle still never put anything on air. So I went back to the laptop's built-in Realtek radio, the one I had given up on, and tried again with `CDPSvc` stopped.

The iPad saw the packet. And the band lit up red.

<!-- PHOTO 2: the band lit up red (or nRF Connect on the iPad showing the 0x0183 packet). Replace this comment with:-->
![Well, it's all red now](/images/blog/magicband-windows/photo-2.jpg)


> We fucking made it baby - [Hardwell, Ultra Miami 2024](https://youtu.be/w3zCxh-70Ms?t=137)

And it turned out the Realtek's old "failure" had never been the Realtek's fault. It was `CDPSvc` all along.

If you're trying this yourself on Windows, here's the short version:

1. Check that your adapter actually transmits. Use a second device (phone, tablet) running a BLE scanner with filters off. Don't trust "Started."
2. If the publisher is stuck in **Waiting**, stop `CDPSvc` (admin PowerShell: `Stop-Service CDPSvc -Force`). I set mine to Manual so it doesn't come back at every sign-in. Fair warning: Phone Link and Nearby Share take a nap while it's off.
3. Results will vary by adapter. Mine works with the built-in Realtek on Windows 11. The USB dongle never transmitted at all.

## What the laptop can do now

Once the radio was cooperating, it was time to play.

- **Palette colors.** Red, green, blue, cyan, pink, white, orange, yellow-orange: all good. The one called "purple" in the community palette didn't show on my band on the first try, though.
- **Any color, really.** There's a 6-bit RGB command, so I can type a hex code like `#FF1493` and get something close on the band.
- **Vibration.** Every pattern I tried buzzed.
- **Effects.** Rainbow, a palette cycle, a lightning-style white blink, cross-fades, two-color (center and ring), five-color (one per LED), and a circling animation. For the effects that take colors, I can pick the colors myself.

And the wand? Here's the part that got me: **the Starlight wand follows the same commands.** Every effect I sent from the laptop showed up on the wand too (five-color only shows two of its colors there), and so did a custom RGB green. Turns out the wand doesn't just listen to the parade, it listens to my PC.

Of course, it couldn't be complete without a proper mission control. So I built a small Streamlit panel for the band and wand, with color pickers, an effect list, vibration, and an off button. Every button runs the same command-line script, so the panel and the terminal always send identical bytes.

<!-- PHOTO 3: the Streamlit panel, controllingh. Replace this comment with: -->
![Better effects!](/images/blog/magicband-windows/photo-3.jpg)


The code, panel included, is here: [files/magicband-windows on GitHub](https://github.com/bu1th4nh/bu1th4nh.github.io/tree/master/files/magicband-windows). The README has the setup steps, including the `CDPSvc` part.

One small observation I'm still chewing on: the wand's own "share my color" packet is believed to contain a rolling code. Two of my captures, a few minutes apart, repeated the same middle bytes, with only the color byte changing. That's two captures from one wand, so I'm calling it an observation, not a finding.

## Playing it safe

My MagicBand is a Cinderella 75th Anniversary edition, and I'd very much like it to stay a working MagicBand. So I set some ground rules:

- **Broadcast only, never connect.** The band also supports a connected, "Alexa Gadget"-style mode, with custom frame-by-frame animations. But that path needs Disney-issued tokens tied to an account, and it sits right next to the band's firmware-update service. Hard pass.
- **Short broadcasts.** My script refuses anything longer than 10 seconds of air time. Everything that worked took effect within 3 to 5.
- **No "always on" for unknown effects.** Untested captures only get their own short timing, so nothing gets stuck running on the band.
- **Home only.** These broadcasts reach every band and wand in range. Please don't do this in the parks or around other guests. The magic there belongs to the show.

## A note on how this got built

Full disclosure: I had a few class projects going on at the same time, so I used an AI coding assistant (Claude Code) to cut down the investigation time. It searched the docs, wrote and ran the scripts, and helped narrow down the `CDPSvc` culprit. The parts it couldn't do were mine: watching the band, the wand, and the iPad scanner at every step, and deciding what was safe to send to my band.

## What's next

Anyway, there's still a pile of park-show captures I haven't tested, and I'd love to see whether the wand's own share packet can be sent from the laptop too.

And yes, Cinderella, I'll keep the spellcasting out of the Kingdom. But I'm absolutely telling you the Fairy Godmother now has a Python script.

See you at the parade, my dear Kingdom.
