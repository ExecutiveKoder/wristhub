"""HTTP API. Watches use sealed messages, the WristHub page an admin login."""

from __future__ import annotations

import asyncio
import base64
import json
import logging

from aiohttp import web
import voluptuous as vol

from homeassistant.auth.models import User
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, EVENT_STATE_CHANGED
from homeassistant.core import Context, Event, callback
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers.http import KEY_HASS, HomeAssistantView
from homeassistant.helpers.json import json_dumps

from .announce import SayView
from .const import DOMAIN
from .manager import Manager, Problem
from .sealed import Exchange, open_request

_LOGGER = logging.getLogger(__name__)
PING_SECONDS = 25


def _manager(request: web.Request) -> Manager:
    manager = request.app[KEY_HASS].data.get(DOMAIN)
    if manager is None:
        raise web.HTTPServiceUnavailable
    return manager


async def _body(request: web.Request) -> dict:
    try:
        body = json.loads(await request.text() or "{}")
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise web.HTTPBadRequest
    return body


class PairView(HomeAssistantView):
    """Pairing, before the watch has a secret. See pairing.py."""

    url = "/api/wristhub/pair"
    name = "api:wristhub:pair"
    requires_auth = False

    async def post(self, request: web.Request) -> web.Response:
        """Run one step."""
        pairing = _manager(request).pairing
        body = await _body(request)
        match body.get("step"):
            case "start":
                if (reply := pairing.start(body.get("commitment"))) is None:
                    return self.json_message("Too many tries. Wait 10 minutes.", 429)
                return self.json({"app": DOMAIN, **reply})
            case "reveal":
                if (reply := pairing.reveal(body)) is None:
                    return self.json_message("Start again.", 400)
                return self.json(reply)
            case "ready":
                if (ready := pairing.ready(body.get("id"))) is None:
                    return self.json_message("The code ran out. Start again.", 410)
                return self.json({"ready": ready})
        raise web.HTTPBadRequest


class WatchView(HomeAssistantView):
    """The only door for paired watches. Everything through it is sealed, see sealed.py."""

    url = "/api/wristhub/watch"
    name = "api:wristhub:watch"
    requires_auth = False

    async def post(self, request: web.Request) -> web.StreamResponse:
        """Open one request, check it, do it and seal the answer."""
        manager = _manager(request)
        exchange = open_request(await request.read(), manager.secret_for)
        if exchange is None:
            # Counts towards Home Assistant's IP ban.
            raise web.HTTPUnauthorized
        body = exchange.body
        if refusal := manager.fresh.check(body.get("epoch"), exchange.message_id):
            return self._sealed(exchange, refusal)
        owner = await manager.owner(exchange.key_id)
        if owner is None:
            return self._sealed(exchange, {"cancelled": True})
        if body.get("op") == "goodbye":
            await manager.forget(exchange.key_id)
            return self._sealed(exchange, {"ok": True})
        if body.get("op") == "push":
            try:
                await manager.set_push(exchange.key_id, body.get("token"), body.get("kind"))
            except Problem as err:
                return self._sealed(exchange, {"error": str(err)})
            return self._sealed(exchange, {"ok": True})
        if body.get("op") == "stream":
            return await self._stream(request, manager, exchange)
        try:
            answer = await self._run(request, manager, owner, body)
        except (Problem, Unauthorized) as err:
            answer = {"error": str(err) or "Your account isn't allowed to do that."}
        except (HomeAssistantError, ValueError, vol.Invalid) as err:
            _LOGGER.warning("A watch's request failed: %s", err)
            answer = {"error": "That didn't work. Try again."}
        return self._sealed(exchange, answer)

    @staticmethod
    def _sealed(exchange: Exchange, answer: dict) -> web.Response:
        return web.Response(body=exchange.reply(answer), content_type="application/octet-stream")

    async def _run(self, request: web.Request, manager: Manager, owner: str | User, body: dict) -> dict:
        hass = request.app[KEY_HASS]
        limited = isinstance(owner, str)
        # Siri is off for a limited person until a parent says otherwise.
        if limited and body.get("via") == "siri" and not manager.children[owner].get("siri", False):
            raise Problem("Siri is off for this watch. A grown-up can turn it on in Home Assistant.")
        match body.get("op"):
            case "home":
                return manager.home(owner)
            case "state":
                entity_id = body.get("entity_id")
                state = hass.states.get(entity_id) if isinstance(entity_id, str) else None
                if state is None or not manager.visible(owner, state):
                    raise Problem("That device isn't available.")
                return {"entity": manager.export(owner, state)}
            case "run" if limited:
                await manager.run(owner, body.get("entity_id"), body.get("service"), body.get("data", {}))
                return {"ok": True}
            case "run":
                await manager.run_full(owner, body)
                return {"ok": True}
            case "ask" if limited:
                return {"answer": await manager.ask(owner, body.get("text"))}
            case "ask" if isinstance(body.get("text"), str):
                if (answer := await manager.music.say(owner, body["text"][:200])) is not None:
                    return {"answer": answer}
                from homeassistant.components.conversation import async_converse  # noqa: PLC0415

                previous = body.get("conversation_id")
                result = await async_converse(
                    hass, body["text"][:500], previous if isinstance(previous, str) else None, Context(user_id=owner.id)
                )
                reply = result.as_dict()
                speech = reply["response"].get("speech", {}).get("plain", {}).get("speech")
                return {"answer": speech or "Done.", "conversation_id": reply.get("conversation_id")}
            case "announce":
                return await manager.announcer.say(owner, body)
            case "music":
                return await manager.music.request(owner, body)
            case "camera":
                from homeassistant.components.camera import async_get_image  # noqa: PLC0415

                entity_id = body.get("entity_id")
                state = hass.states.get(entity_id) if isinstance(entity_id, str) else None
                if state is None or state.domain != "camera" or not manager.visible(owner, state):
                    raise Problem("That camera isn't available.")
                # "live" comes from newer watches, with the number of the last picture they got.
                if isinstance(after := body.get("live"), (int, float)) and (live := await manager.live.picture(entity_id, after)):
                    return {"image": base64.b64encode(live[0]).decode(), "number": live[1]}
                try:
                    image = await async_get_image(hass, entity_id, width=480)
                except HomeAssistantError as err:
                    # Some cameras only offer live video, with no still pictures.
                    raise Problem("This camera isn't sending a picture.") from err
                return {"image": base64.b64encode(image.content).decode()}
            case "family" if not limited and owner.is_admin:
                return manager.overview()
            case "family_change" if not limited and owner.is_admin and isinstance(body.get("change"), dict):
                return await change_people(manager, body["change"])
        raise Problem("That isn't possible from this watch.")

    async def _stream(self, request: web.Request, manager: Manager, exchange: Exchange) -> web.StreamResponse:
        """Send live updates. Access is checked again for every single event."""
        hass = request.app[KEY_HASS]
        queue: asyncio.Queue = asyncio.Queue(maxsize=5000)
        task = asyncio.current_task()

        def put(item: object) -> None:
            try:
                queue.put_nowait(item)
            except asyncio.QueueFull:
                # The watch can't keep up. It reconnects and gets a fresh copy.
                task.cancel()

        @callback
        def access_changed() -> None:
            put("home")

        @callback
        def state_changed(event: Event) -> None:
            put(event)

        @callback
        def stopping(_event: Event) -> None:
            put(None)

        response = web.StreamResponse()
        response.content_type = "text/event-stream"
        await response.prepare(request)
        unsubscribe = [
            manager.listen(access_changed),
            hass.bus.async_listen(EVENT_STATE_CHANGED, state_changed),
            hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, stopping),
        ]
        put("home")
        try:
            while True:
                item = None
                try:
                    async with asyncio.timeout(PING_SECONDS):
                        item = await queue.get()
                        if item is None:
                            break
                except TimeoutError:
                    item = "ping"
                owner = await manager.owner(exchange.key_id) if hass.data.get(DOMAIN) is manager else None
                if owner is None:
                    break
                messages = []
                if item == "ping":
                    messages.append({"type": "ping"})
                elif item == "home":
                    messages.append(manager.home(owner))
                else:
                    old, new = item.data["old_state"], item.data["new_state"]
                    if new is not None and manager.visible(owner, new):
                        messages.append({"type": "state", "entity": manager.export(owner, new)})
                    elif new is None and old is not None and manager.visible(owner, old):
                        messages.append({"type": "removed", "entity_id": old.entity_id})
                    # A door's sensor changed, so the door did too.
                    for door, sensor in manager.sensors.items():
                        if sensor == item.data["entity_id"] and (state := hass.states.get(door)) and manager.visible(owner, state):
                            messages.append({"type": "state", "entity": manager.export(owner, state)})
                    for camera in manager.rang(old, new):
                        if manager.visible(owner, camera):
                            manager.live.warm(camera.entity_id)
                            messages.append({"type": "ring", "camera": camera.entity_id})
                for message in messages:
                    await response.write(b"data: " + exchange.event(json_dumps(message).encode()) + b"\n\n")
        except ConnectionError:
            pass
        finally:
            for stop in unsubscribe:
                stop()
        return response


async def change_people(manager: Manager, body: dict) -> dict:
    """Save, remove, pair or unpair. Callers have checked that this is an administrator."""
    person = body.get("id")
    match body.get("action"):
        case "save" if person is None or isinstance(person, str):
            return await manager.save_child(body)
        case "remove" if isinstance(person, str):
            await manager.remove_child(person)
        case "unpair" if isinstance(person, str):
            await manager.unpair(person)
        case "pair" if isinstance(person, str):
            await manager.pair_child(person, body.get("code"))
        case "pair_user" if isinstance(person, str):
            await manager.pair_grownup(person, body.get("code"))
        case "door_sensor":
            await manager.set_sensor(person, body.get("sensor"))
        case "camera":
            await manager.set_camera(person, body)
        case "unpair_user" if isinstance(person, str):
            await manager.unpair_grownup(person)
        case _:
            raise Problem("That request isn't valid.")
    return {"ok": True}


class ParentView(HomeAssistantView):
    """Admins only."""

    url = "/api/wristhub/parent"
    name = "api:wristhub:parent"

    @staticmethod
    def _check(request: web.Request) -> Manager:
        if not request["hass_user"].is_admin:
            raise web.HTTPForbidden
        return _manager(request)

    async def get(self, request: web.Request) -> web.Response:
        """Return people and devices."""
        manager = self._check(request)
        if not manager.push.ready:
            await manager.push.load()
        return self.json({**manager.overview(), **manager.doors(), **manager.cameras(), "alarm": manager.alarm(), "alerts": manager.alerts.page(), "music": await manager.music.page(), "users": await manager.full_access()})

    async def post(self, request: web.Request) -> web.Response:
        """Change people from the WristHub page."""
        manager = self._check(request)
        try:
            body = await _body(request)
            # Not in change_people, which watches can reach: a PIN must not be replaceable from a wrist.
            if body.get("action") == "alarm_pin":
                await manager.set_pin(body.get("pin"))
                return self.json({"ok": True})
            if body.get("action") in ("alert", "alert_remove"):
                return self.json(await manager.change_alert(body))
            if body.get("action") == "music":
                return self.json(await manager.change_music(body))
            if body.get("action") == "alert_test":
                return self.json(await manager.test_alert(body.get("id")))
            return self.json(await change_people(manager, body))
        except Problem as err:
            return self.json_message(str(err), 400)


VIEWS = (PairView, WatchView, ParentView, SayView)
