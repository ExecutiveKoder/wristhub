# How to use WristHub

- [Get the app on your watch](#get-the-app-on-your-watch)
- [Install it in Home Assistant](#install-it-in-home-assistant)
- [Connect a watch](#connect-a-watch)
- [Set limits for a child or guest](#set-limits-for-a-child-or-guest)
- [Use it on the watch](#use-it-on-the-watch)
- [Garage doors and gates](#garage-doors-and-gates)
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

### With HACS

1. Open **HACS**, click the three dots at the top right and choose **Custom repositories**.
2. Paste `https://github.com/ExecutiveKoder/wristhub`, choose **Integration** and click **Add**.
3. Find **WristHub** in HACS and click **Download**.
4. Restart Home Assistant.
5. Go to **Settings > Devices & services > Add integration**, search for **WristHub** and choose it.
6. Keep port **8124** unless something else uses it.

**WristHub** now appears in the sidebar. Only administrators can see it.

### Without HACS

1. Download this repository and copy `custom_components/wristhub` into the `custom_components` folder in your Home Assistant configuration. Make that folder if it isn't there.
2. Continue from step 4 above.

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
3. Anything marked **Off by default** needs its own switch, even when its room is on. That covers locks, garage doors, gates, heating, scenes, scripts, buttons and outlets.
4. Tap a **star** to put a device on their first screen. They can have up to 10.
5. Connect their watch with the 6 numbers.

![Choosing what one person can use](../images/page.png)

Changes save by themselves and reach the watch within seconds.

**Be careful with scripts, scenes and light groups.** Allowing one allows everything it does.

Alarms and cameras can't be given to people with limits.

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

## Lost, replaced or handed-down watches

- **Lost:** on the WristHub page, choose the person and click **Disconnect watch**. For full access, open the person and click **Sign out watches**. It stops working straight away.
- **New watch for a person with limits:** connect the new one. It replaces the old one, and their settings stay.
- **Handing a watch to someone else:** on the watch, choose **Sign out** in Settings, or **Disconnect** under **About this watch**. Then connect it again for the new person.

## Update or remove it

- **Update:** HACS shows when there's a new version. Download it and restart Home Assistant. Watches stay connected.
- **Remove:** go to **Settings > Devices & services > WristHub** and delete it. Then remove it from HACS and restart.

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

**The WristHub page looks old after an update.**
Restart Home Assistant, then reload the page with Cmd + Shift + R, or Ctrl + Shift + R on Windows.

**Still stuck?**
[Open an issue](https://github.com/ExecutiveKoder/wristhub/issues) or email support@smashrockmedia.com. Say which watch, watchOS version and Home Assistant version you have. The build number is under **Settings** or **About this watch**.
