# How to use WristHub

- [Get the app on your watch](#get-the-app-on-your-watch)
- [Install it in Home Assistant](#install-it-in-home-assistant)
- [Connect a watch](#connect-a-watch)
- [Set limits for a child or guest](#set-limits-for-a-child-or-guest)
- [Use it on the watch](#use-it-on-the-watch)
- [Garage doors and gates](#garage-doors-and-gates)
- [Cameras and doorbells](#cameras-and-doorbells)
- [Home alarm](#home-alarm)
- [Music](#music)
- [Announcements](#announcements)
- [Siri](#siri)
- [Lost, replaced or handed-down watches](#lost-replaced-or-handed-down-watches)
- [Update or remove it](#update-or-remove-it)
- [Fix a problem](#fix-a-problem)

## Get the app on your watch

<!-- app-link -->
**Coming soon.** WristHub is on its way to the App Store, and the download link will be here once Apple approves it.
<!-- /app-link -->

1. On the watch, press the Digital Crown and open the **App Store**.
2. Search for **WristHub** and tap **Get**.

You don't need an iPhone. The watch needs watchOS 26 or later, which you can check on the watch under **Settings > General > About**.

## Install it in Home Assistant

### From the Marketplace

The Marketplace is the new name for HACS. It has been built into Home Assistant since version 2026.11.

1. Go to **Settings > Marketplace**. The first time, accept the warning about community projects.
2. Choose **Add from link**, enter `https://github.com/ExecutiveKoder/wristhub` and choose **Integration**. It may ask you to connect a GitHub account.
3. Open **WristHub** there and click **Install**.
4. If Home Assistant asks to restart, let it.
5. Go to **Settings > Devices & services > Add integration**, search for **WristHub** and choose it.
6. Keep port **8124** unless something else uses it.

**WristHub** now appears in the sidebar. Only administrators can see it.

### By hand

1. Download this repository and copy `custom_components/wristhub` into the `custom_components` folder in your Home Assistant configuration. Make that folder if it isn't there.
2. Restart Home Assistant, then continue from step 5 above.

If you run Home Assistant in Docker without host networking, publish port 8124 too.

## Connect a watch

Each watch is connected to one person. There are two kinds:

| | Can use | Good for |
|---|---|---|
| **Full access** | Everything that Home Assistant user can | You and your partner |
| **People with limits** | Only what you switch on | Children, guests, a sitter |

1. Make sure the watch is on your home Wi-Fi.
2. On the watch, open **WristHub**, tap **Connect** and type your Home Assistant's address, such as `192.168.1.10`. Then tap **Next**.
3. If the watch asks to find devices on your network, tap **Allow**.
4. The watch shows **6 numbers**.
5. In Home Assistant, open **WristHub** in the sidebar. Open the person under **Full access**, or choose them under **People with limits**.
6. Type the 6 numbers and click **Connect**.

![The connect screen, a light and a room on the watch](../images/setup-and-use.png)

The numbers prove that the watch and your server are really talking to each other, so only type numbers you can see on a watch in front of you.

## Set limits for a child or guest

1. On the WristHub page, type a name under **People with limits** and click **Add**.
2. Switch on the rooms they may use. Open a room to choose single devices.
3. Anything marked **Off by default** needs its own switch, even when its room is on. That covers locks, garage doors, gates, cameras, alarms, heating, scenes, scripts, buttons and outlets.
4. Tap a **star** to put a device on their first screen. They can have up to 10.
5. Connect their watch with the 6 numbers.

![Choosing what one person can use](../images/page.png)

Changes save by themselves and reach the watch within seconds.

**Be careful with scripts, scenes and light groups.** Allowing one allows everything it does.

An administrator can also change these limits from their own watch: swipe up to **More** and tap **Family**.

## Use it on the watch

Swipe up or turn the Digital Crown to move between pages.

- **Favourites** come first. To add one, open a device and tap the star. You can have up to 10.
- **Rooms** come next. Tap a room to see what's in it.
- **More** has everything by type, search and settings.

On a device:

- **Tap** a tile to switch it on or off.
- **Tap the three dots** for more, such as brightness, colour or volume.
- **Doors and gates** ask before they move.
- **Locks** need a one-second hold to unlock.
- **The microphone** takes a spoken or typed command.

You can also put a device on your watch face. Edit the face, choose a complication and pick **WristHub**.

## Garage doors and gates

WristHub treats something as a door when it has any of these:

- the garage, gate or door type in Home Assistant
- a garage, gate or door icon, such as `mdi:garage`
- a name that ends in "garage door"

This works for scripts, buttons and switches too, so a garage door opened by a script behaves like any other. Set the icon on the script itself. An icon set only on a dashboard card isn't visible to WristHub.

### Show whether it's really open

A script can't tell whether a door is open, and some doors report it wrongly. If you have a door sensor:

1. On the WristHub page, find the **Doors** box.
2. Next to the door, choose its sensor. The list shows "open now" or "closed now", so you can check it against the real door.

Every watch then shows what the sensor says. Without a sensor, a script says "Open or close".

**Check it once while you can see the door.** If a script moves the door both ways, a wrong sensor could make "Open" close it.

## Cameras and doorbells

Any camera in Home Assistant that gives pictures can be shown on the watch. Live video and the doorbell need **version 1.1 of the watch app**, which is coming after 1.0. Until then, cameras show still pictures.

On the WristHub page, find the **Cameras** box and open a camera:

- **Door or lock it opens** puts a button for that door under the picture. It asks before it does anything.
- **Doorbell button** is what tells WristHub someone rang. It's filled in by itself when the camera and its button are one device. If the ring comes from something else, such as UniFi Access, choose that.

When the doorbell rings, every watch that may see the camera and has WristHub open buzzes and shows it. Apple doesn't let an app open itself, so nothing happens on a watch where it's closed.

If the picture freezes, it dims and says **Not live**.

**Slow video?** The camera's box shows how the last live view went. If the number "here" is low, turn on a lower resolution stream for that camera in Home Assistant, and WristHub will use it. If only the number "on the watch" is low, it's the watch's connection. A watch near its iPhone may use Bluetooth, which is slower than Wi-Fi.

Some cameras only offer live video in a form WristHub can't read, or send everything through their maker's own cloud. So far we've only tested with a UniFi doorbell.

## Home alarm

Your alarm is under **Home Alarm** on the watch. Arming and disarming both need a PIN.

- **If Home Assistant asks for a PIN for your alarm,** use that same PIN on the watch. Your alarm checks it, and there's nothing to set up.
- **If it never asks,** set a PIN in the **Home Alarm** box on the WristHub page. People with limits can't use the alarm until you do.

After 5 tries that don't work, that person must wait 5 minutes, and longer each time after that. Your wall keypad isn't affected.

**"The alarm didn't change"** means the PIN was wrong, or a door or window is open.

**Test it once while you're home,** with a wrong PIN first and then the right one. Some alarm panels have a setting that lets them arm without checking a PIN.

WristHub is a handy extra, not a replacement for your keypad. Keep a way to disarm that doesn't depend on a watch or your network.

## Music

Needs **version 1.1 of the watch app** and [Music Assistant](https://www.music-assistant.io), with its integration added to Home Assistant under **Settings > Devices & services**.

On the WristHub page, find the **Music** box:

- **Switch on the speakers** watches may use. Anything with "speaker" in its name starts on. Televisions and the rest start off.
- **Choose what plays** when somebody just says "play music".

People with limits only get the speakers you switch on for them, under **Music**. They can't play in other rooms, or stop music that someone else is playing there.

On the watch, tap the **Music** tile:

- **Rooms** (bottom left): tick one, several or all of them. You can add or remove a room while music plays.
- **Choose** (bottom right): pick a playlist or station, or say what to play.
- **The crown** changes the volume of all the ticked rooms together. A quieter room stays the quieter one.

You can also use the microphone in WristHub: "Play music in kitchen and family room."

**It says it's playing, but there's no sound?** If your speakers are on a separate network (VLAN), two things must be allowed in your firewall: Home Assistant reaching the speakers, and the speakers reaching Home Assistant. Allowing replies isn't enough, because the speakers open connections of their own. Give the speakers fixed addresses so the rules keep working.

## Announcements

Needs the same things as music. Your own voice plays on your speakers, after a short chime. Music pauses for it and then carries on.

1. On the WristHub page, choose a person with limits and switch on **Announcements**. It's off until you do. People with full access already have it.
2. On the watch, open **Music** and tap the **megaphone**.
3. Tap the microphone, speak for up to 20 seconds, and tap again to send.

It plays in every room that person can use. Tap the button at the bottom to choose fewer.

## Siri

Needs **version 1.1 of the watch app**. Every phrase ends with the app's name, because that's how Apple's Siri works with apps:

- "Turn on the kitchen lights in WristHub"
- "Play music in all rooms in WristHub"
- "Pause the music in WristHub"
- "Announce in WristHub" opens the page with the microphone

People with limits need the **Siri** switch on their page. Siri never opens doors, unlocks anything or works the alarm. It only opens the page, where you confirm.

## Lost, replaced or handed-down watches

- **Lost:** on the WristHub page, choose the person and click **Disconnect watch**. For full access, open the person and click **Sign out watches**. It stops working straight away.
- **New watch for a person with limits:** connect the new one. It replaces the old one, and their settings stay.
- **Handing a watch to someone else:** on the watch, choose **Sign out** in Settings, or **Disconnect** under **About this watch**. Then connect it again for the new person.

## Update or remove it

- **Update:** Home Assistant shows when there's a new version under **Settings > Updates**. Install it and restart. Watches stay connected.
- **Remove:** go to **Settings > Devices & services > WristHub** and delete it. Then remove it from the Marketplace and restart.

## Fix a problem

**The watch says "Nothing answered there".**
Check that the watch is on your home Wi-Fi, that the address is right and that WristHub has been added in Home Assistant. If your watch is on a separate network (VLAN) from Home Assistant, that network must be allowed to reach port 8124.

**"This Home Assistant's encryption library is too old".**
Update Home Assistant. WristHub needs OpenSSL 3.5 or later, which current versions include.

**The 6 numbers aren't accepted.**
They run out after 10 minutes. Start again on the watch and use the new ones.

**"Too many tries".**
Wait 10 minutes, then start again.

**A device is missing on someone's watch.**
Check that it's switched on for them, and that it's in a room. Devices without a room are at the bottom, under **No room**. Hidden devices aren't shown.

**A door shows open when it's closed.**
Choose its sensor in the **Doors** box. See [Show whether it's really open](#show-whether-its-really-open).

**"Open the Marketplace and read the warning first".**
Go to **Settings > Marketplace** once, accept the warning, then try the update again.

**The WristHub page looks old after an update.**
Restart Home Assistant, then reload the page with Cmd + Shift + R, or Ctrl + Shift + R on Windows.

**Still stuck?**
[Open an issue](https://github.com/ExecutiveKoder/wristhub/issues) or email support@smashrockmedia.com. Say which watch, watchOS version and Home Assistant version you have. The build number is under **Settings** or **About this watch**.
