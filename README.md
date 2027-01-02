<p align="center"><img src="images/logo.png" width="110" alt="WristHub logo"></p>

<h1 align="center">WristHub for Home Assistant</h1>

<p align="center"><b>Your home, on your wrist.</b><br>
Control Home Assistant straight from an Apple Watch. No iPhone needed. No cloud.<br>
<b>Protected with post-quantum encryption.</b></p>

![WristHub on Apple Watch: favourites, rooms, a child's watch, and a garage door asking before it opens](images/watch.png)

## 🔐 Post-quantum encryption, built in

**Everything between your watch and your home is protected with post-quantum encryption.**

Someone could record encrypted traffic today and try to unlock it years from now with a quantum computer. WristHub is designed with that in mind, because it opens your doors.

- **ML-KEM-768**, the post-quantum standard published by NIST (FIPS 203), agrees the secret between your watch and your server
- **AES-256** seals every message with that secret
- **Two layers**, one inside the other, so your doors don't rely on a single lock

**It's always on.** There's nothing to set up, and no setting to turn it off. [See how it works](#how-its-protected)

## Why WristHub

Most watch apps need an iPhone nearby. WristHub doesn't. The watch talks directly to your own Home Assistant over your Wi-Fi, so it works for a child who has a watch but no phone, and it keeps working when your internet is down.

- **Works without a phone.** Install it on the watch, connect once, and leave the phone in a drawer.
- **Made for families.** Give each child or guest their own account, with only the rooms and devices you choose.
- **Doors ask first.** Garage doors and gates ask before they move. Unlocking a lock needs a one-second hold.
- **Arm and disarm your alarm.** Arm home, away or night, and disarm, with your PIN every time.
- **See who's at the door.** When your doorbell rings and WristHub is open, the watch buzzes and shows the camera live.*
- **Play music in any mix of rooms.** Tick the rooms, pick a playlist or say an artist, and turn the crown for volume.*
- **Announce.** Say "dinner's ready" into your watch and it plays on your speakers, in your own voice.*
- **Use Siri.** "Turn off the kitchen lights in WristHub." Siri never opens doors or works the alarm.*
- **Private.** No cloud service, no account, no tracking and no subscription.
- **Quick to use.** Up to 10 favourites on the first screen, then your rooms, then everything else.

It works with lights, switches, locks, garage doors, blinds, climate, music, fans, vacuums, scenes, scripts, sensors, cameras and alarms.

\* These need **version 1.1 of the watch app**, which is coming after 1.0. Until then, cameras show still pictures. Music and announcements also need [Music Assistant](https://www.music-assistant.io).

## What you need

| | |
|---|---|
| **Home Assistant** | 2026.11 or later |
| **Apple Watch** | watchOS 26 or later: Series 6, SE 2, the first Ultra, or newer |
| **The WristHub app** | Free, on the watch. [Get it here](#1-get-the-app-on-your-watch) |
| **The WristHub add-on** | Free, in Home Assistant. That's this page |

You need both: the app on your watch, and the add-on in Home Assistant.

## Install

### 1. Get the app on your watch

<!-- app-link -->
**Coming soon.** WristHub is on its way to the App Store, and the download link will be here once Apple approves it.
<!-- /app-link -->

You don't need an iPhone. On the watch, open the **App Store**, search for **WristHub** and install it. On a child's watch with Ask to Buy, you'll get a request to approve.

### 2. Add it to Home Assistant

Click this button to open WristHub in the **Marketplace**, the new name for HACS, then click **Install**. If Home Assistant asks to restart, let it.

[![Open WristHub in the Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=ExecutiveKoder&repository=wristhub&category=integration)

The first time, the Marketplace asks you to accept its warning about community projects and to connect a GitHub account.

Then click this one to switch it on:

[![Add WristHub to Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=wristhub)

### 3. Connect a watch

1. On the watch, open **WristHub**, tap **Connect** and enter your Home Assistant's address, such as `192.168.1.10`.
2. In Home Assistant, open **WristHub** in the sidebar and choose who the watch is for.
3. Type the 6 numbers the watch is showing.

That's it. **[Read the full how-to guide](docs/HOW-TO.md)** for installing by hand, setting limits for children, garage doors, cameras, alarms, music and fixing problems.

## You decide what each person can use

![The WristHub page in Home Assistant, with a list of people and the rooms each one can use](images/page.png)

Locks, garage doors, cameras, alarms, heating, scenes and scripts stay **off** until you switch each one on, even when the rest of the room is allowed. Take something away and it's gone from the watch within seconds.

Your Home Assistant enforces the limits, not the watch, so they can't be bypassed from the watch.

## How it's protected

- **Your server only.** A watch works only with the Home Assistant it was connected to. It won't control one at a friend's house.
- **Two locks.** The outer one is **TLS 1.3**, using the post-quantum X25519MLKEM768 key exchange that current Apple Watches and Home Assistant both support. Inside that, every message is always sealed again with **AES-256-GCM**, using a secret only the watch and your server hold.
- **Nothing to steal on the way.** The secret is agreed with **ML-KEM-768** and is never sent. Recorded messages can't be replayed.
- **No Home Assistant password on the watch.** Lost a watch? Disconnect it from the WristHub page.

**One honest detail:** the server's own certificate still uses a standard signature, because Apple's TLS can't check post-quantum ones yet. The sealed layer doesn't rely on that certificate, so forging it wouldn't let anyone read or send commands.

WristHub is custom code built from standard parts. It has automated tests but **has not had an independent security review**. The secrets are kept in Home Assistant's `.storage` folder, so protect your backups.

Found a security problem? Please email support@smashrockmedia.com instead of opening a public issue.

## Good to know

- WristHub works on your home network. It doesn't work away from home yet.
- The app has no push notifications, because Apple only delivers those through its own cloud. The doorbell shows up only while WristHub is open. The add-on has code for them, but it does nothing unless an administrator adds an Apple key of their own. See the [privacy policy](PRIVACY.md).
- Music and announcements have only been tested with Arylic speakers so far.
- Camera video has no sound.

## Help

- [How-to guide](docs/HOW-TO.md)
- [Report a problem](https://github.com/ExecutiveKoder/wristhub/issues)
- [Privacy policy](PRIVACY.md)
- support@smashrockmedia.com

Made by Smashrock Media Inc. Not affiliated with Apple, Home Assistant or Nabu Casa.
