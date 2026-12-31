<p align="center"><img src="images/logo.png" width="110" alt="WristHub logo"></p>

<h1 align="center">WristHub for Home Assistant</h1>

<p align="center"><b>Your home, on your wrist.</b><br>
Control Home Assistant straight from an Apple Watch. No iPhone needed. No cloud.</p>

![WristHub on Apple Watch: favourites, rooms, a child's watch, and a garage door asking before it opens](images/watch.png)

## Why WristHub

Most watch apps need an iPhone nearby. WristHub doesn't. The watch talks directly to your own Home Assistant over your Wi-Fi, so it works for a child who has a watch but no phone, and it keeps working when your internet is down.

- **Works without a phone.** Install it on the watch, connect once, and leave the phone in a drawer.
- **Made for families.** Give each child or guest their own account, with only the rooms and devices you choose.
- **Doors ask first.** Garage doors and gates ask before they move. Unlocking a lock needs a one-second hold.
- **Private.** No cloud service, no account, no tracking and no subscription.
- **Quick to use.** Up to 10 favourites on the first screen, then your rooms, then everything else.
- **Built for the future.** Post-quantum encryption, all the way between the watch and your server.

It works with lights, switches, locks, garage doors, blinds, climate, music, fans, vacuums, scenes, scripts and sensors. Watches with full access also get cameras and alarms.

## What you need

| | |
|---|---|
| **Home Assistant** | 2026.11 or later |
| **Apple Watch** | watchOS 26 or later: Series 6, SE 2, the first Ultra, or newer |
| **On the watch** | The WristHub app, from the App Store (coming soon) |

This page is the Home Assistant half of WristHub. You need both halves.

## Install

### 1. Add it to Home Assistant

With [HACS](https://hacs.xyz) installed, click this button, then **Download**, and restart Home Assistant:

[![Open WristHub in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=ExecutiveKoder&repository=wristhub&category=integration)

Then click this one to switch it on:

[![Add WristHub to Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=wristhub)

### 2. Connect a watch

1. On the watch, open **WristHub**, tap **Connect** and enter your Home Assistant's address, such as `192.168.1.10`.
2. In Home Assistant, open **WristHub** in the sidebar and choose who the watch is for.
3. Type the 6 numbers the watch is showing.

That's it. **[Read the full how-to guide](docs/HOW-TO.md)** for installing without HACS, setting limits for children, garage doors and fixing problems.

## You decide what each person can use

![The WristHub page in Home Assistant, with a list of people and the rooms each one can use](images/page.png)

Locks, garage doors, heating, scenes and scripts stay **off** until you switch each one on, even when the rest of the room is allowed. Take something away and it's gone from the watch within seconds.

Your Home Assistant enforces the limits, not the watch, so they can't be bypassed from the watch.

## How it's protected

- **Your server only.** A watch works only with the Home Assistant it was connected to. It won't control one at a friend's house.
- **Two locks.** Connections use TLS 1.3 with a post-quantum key exchange. Inside that, every message is sealed again with a secret only the watch and your server hold.
- **Nothing to steal on the way.** The secret is agreed with ML-KEM-768 and is never sent. Recorded messages can't be replayed.
- **No Home Assistant password on the watch.** Lost a watch? Disconnect it from the WristHub page.

WristHub is custom code built from standard parts. It has automated tests but **has not had an independent security review**. The secrets are kept in Home Assistant's `.storage` folder, so protect your backups.

Found a security problem? Please email support@smashrockmedia.com instead of opening a public issue.

## Good to know

- WristHub works on your home network. It doesn't work away from home yet.
- There are no push notifications, because Apple only delivers those through its own cloud.
- Cameras show a new picture every two seconds, not live video.

## Help

- [How-to guide](docs/HOW-TO.md)
- [Report a problem](https://github.com/ExecutiveKoder/wristhub/issues)
- [Privacy policy](PRIVACY.md)
- support@smashrockmedia.com

Made by Smashrock Media Inc. Not affiliated with Apple, Home Assistant or Nabu Casa.
