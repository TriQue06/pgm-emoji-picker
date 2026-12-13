"""Regular Wayland selection via ext-data-control-v1, leaving PRIMARY alone."""
import ctypes as C
import os

from PySide6.QtCore import QSocketNotifier, QTimer

P, U, I, S = C.c_void_p, C.c_uint32, C.c_int, C.c_char_p
lib = C.CDLL("libwayland-client.so.0")


class Message(C.Structure):
    _fields_ = [("name", S), ("signature", S), ("types", C.POINTER(P))]


class Interface(C.Structure):
    _fields_ = [("name", S), ("version", I), ("method_count", I),
                ("methods", C.POINTER(Message)), ("event_count", I),
                ("events", C.POINTER(Message))]


def function(name, result, *args):
    method = getattr(lib, "wl_" + name)
    method.restype, method.argtypes = result, args
    return method


connect = function("display_connect", P, S)
disconnect = function("display_disconnect", None, P)
dispatch = function("display_dispatch", I, P)
roundtrip = function("display_roundtrip", I, P)
flush = function("display_flush", I, P)
get_fd = function("display_get_fd", I, P)
add_listener = function("proxy_add_listener", I, P, C.POINTER(P), P)
proxy_destroy = function("proxy_destroy", None, P)
marshal = function("proxy_marshal_flags", P, P, U, C.POINTER(Interface), U, U)

registry = Interface.in_dll(lib, "wl_registry_interface")
seat = Interface.in_dll(lib, "wl_seat_interface")
callback_interface = Interface.in_dll(lib, "wl_callback_interface")
manager, device, source, offer = [
    Interface(("ext_data_control_" + name + "_v1").encode(), 1)
    for name in ("manager", "device", "source", "offer")
]


def messages(interface, owner, definitions):
    array = (Message * len(definitions))()
    for index, (name, signature, *types) in enumerate(definitions):
        pointers = (P * len(types))(*(C.addressof(item) if item else None for item in types))
        array[index] = Message(name.encode(), signature.encode(), pointers if types else None)
        # Keep each type array alive with the protocol descriptors.
        owner.append(pointers)
    owner.append(array)
    return len(array), array


_protocol = []
for desc, requests, events in (
    (manager, (("create_data_source", "n", source), ("get_data_device", "no", device, seat),
               ("destroy", "")), ()),
    (device, (("set_selection", "?o", source), ("destroy", ""), ("set_primary_selection", "?o", source)),
     (("data_offer", "n", offer), ("selection", "?o", offer), ("finished", ""),
      ("primary_selection", "?o", offer))),
    (source, (("offer", "s"), ("destroy", "")), (("send", "sh"), ("cancelled", ""))),
    (offer, (("receive", "sh"), ("destroy", "")), (("offer", "s"),)),
):
    desc.method_count, desc.methods = messages(desc, _protocol, requests)
    desc.event_count, desc.events = messages(desc, _protocol, events)


class Clipboard:
    MAX_BYTES = 32 * 1024 * 1024
    MARKER = b"application/x-local-emoji-panel"
    SECRET = b"x-kde-passwordManagerHint"
    X11_CONTROL_TARGETS = {b"TARGETS", b"MULTIPLE", b"TIMESTAMP", b"SAVE_TARGETS", b"DELETE", b"INCR"}

    def __init__(self):
        self.listeners = {}
        self.offers = {}
        self.sources = {}
        self.selection = None
        self.generation = 0
        self.dev = self.mgr = self.seat = None
        self.pending = None
        self.available = False
        self.display = connect(None)
        if not self.display:
            return
        reg = marshal(self.display, 1, C.byref(registry), 1, 0, P())
        self.listen(reg, [
            ((U, S, U), self.global_added),
            ((U,), lambda *_: None),
        ])
        if roundtrip(self.display) < 0 or not self.mgr or not self.seat:
            return
        self.dev = marshal(self.mgr, 1, C.byref(device), 1, 0, P(), P(self.seat))
        self.listen(self.dev, [
            ((P,), self.offer_added),
            ((P,), self.selection_changed),
            ((), self.finished),
            ((P,), lambda _proxy, clipboard_offer: self.drop_offer(clipboard_offer)),
        ])
        self.available = roundtrip(self.display) >= 0
        self.notifier = QSocketNotifier(get_fd(self.display), QSocketNotifier.Type.Read)
        self.notifier.activated.connect(self.dispatch)

    def global_added(self, reg, name, interface, _version):
        if interface == manager.name and not self.mgr:
            self.mgr = marshal(reg, 0, C.byref(manager), 1, 0, U(name), S(interface), U(1), P())
        if interface == seat.name and not self.seat:
            self.seat = marshal(reg, 0, C.byref(seat), 1, 0, U(name), S(interface), U(1), P())
            self.listen(self.seat, [((U,), lambda *_: None)])

    def listen(self, proxy, events):
        callbacks = [C.CFUNCTYPE(None, P, P, *types)(lambda _, *args, cb=cb: cb(*args))
                     for types, cb in events]
        array = (P * len(callbacks))(*(C.cast(callback, P) for callback in callbacks))
        self.listeners[proxy] = (array, callbacks)
        add_listener(proxy, array, None)

    def dispatch(self, *_):
        if dispatch(self.display) < 0:
            self.notifier.setEnabled(False)
            self.finished()

    def finished(self, *_):
        self.available = False
        self.generation += 1
        self.finish_snapshot(False)

    def offer_added(self, _proxy, new_offer):
        self.offers[new_offer] = []
        self.listen(new_offer, [((S,), lambda obj, mime: self.offers[obj].append(mime))])

    def drop_offer(self, obj):
        if obj:
            marshal(obj, 1, None, 1, 1)
            self.offers.pop(obj, None)
            self.listeners.pop(obj, None)

    def selection_changed(self, _proxy, new_offer):
        self.drop_offer(self.selection)
        self.selection = new_offer
        self.generation += 1
        self.finish_snapshot(False)
        flush(self.display)

    def snapshot(self, done):
        """Return the generation and original MIME payloads asynchronously."""
        if not self.available or self.pending:
            done(None)
            return
        # XWayland may advertise X11 selection commands alongside the payloads.
        formats = [mime for mime in dict.fromkeys(self.offers.get(self.selection, ()))
                   if mime not in self.X11_CONTROL_TARGETS]
        if len(formats) > 48:
            done(None)
            return
        if not formats:
            done((self.generation, {}))
            return
        self.pending = {"done": done, "data": {}, "readers": {}, "total": 0}
        for mime in formats:
            read_end, write_end = os.pipe2(os.O_CLOEXEC)
            os.set_blocking(read_end, False)
            term = QSocketNotifier(read_end, QSocketNotifier.Type.Read)
            term.activated.connect(lambda *_, fd=read_end: self.read_offer(fd))
            self.pending["readers"][read_end] = (term, mime, bytearray())
            marshal(self.selection, 0, None, 1, 0, S(mime), I(write_end))
            os.close(write_end)
        flush(self.display)
        timeout = QTimer()
        timeout.setSingleShot(True)
        timeout.timeout.connect(lambda: self.finish_snapshot(False))
        self.pending["timeout"] = timeout
        timeout.start(1000)

    def read_offer(self, fd):
        if not self.pending or fd not in self.pending["readers"]:
            return
        term, mime, data = self.pending["readers"][fd]
        try:
            chunk = os.read(fd, 65536)
        except BlockingIOError:
            return
        except OSError:
            self.finish_snapshot(False)
            return
        if chunk:
            self.pending["total"] += len(chunk)
            if self.pending["total"] > self.MAX_BYTES or (mime == self.SECRET and b"secret" in data + chunk):
                self.finish_snapshot(False)
                return
            data.extend(chunk)
            return
        term.setEnabled(False)
        term.deleteLater()
        os.close(fd)
        del self.pending["readers"][fd]
        self.pending["data"][mime] = bytes(data)
        if not self.pending["readers"]:
            self.finish_snapshot(True)

    def finish_snapshot(self, success):
        if not self.pending:
            return
        pending, self.pending = self.pending, None
        pending["timeout"].stop()
        for fd, (term, _, _) in pending["readers"].items():
            term.setEnabled(False)
            term.deleteLater()
            os.close(fd)
        pending["done"]((self.generation, pending["data"]) if success else None)

    def publish(self, formats, delivered=None):
        if not self.available:
            return None
        obj = None
        if formats:
            obj = marshal(self.mgr, 0, C.byref(source), 1, 0, P())
            self.sources[obj] = formats
            self.listen(obj, [((S, I), lambda obj, mime, fd: self.send(obj, mime, fd, delivered)),
                              ((), self.cancelled)])
            for mime in formats:
                marshal(obj, 0, None, 1, 0, S(mime))
        marshal(self.dev, 0, None, 1, 0, P(obj))
        flush(self.display)
        return obj

    def send(self, obj, mime, fd, delivered):
        payload = memoryview(self.sources.get(obj, {}).get(mime, b""))
        os.set_blocking(fd, False)
        writer = QSocketNotifier(fd, QSocketNotifier.Type.Write)

        def finish():
            writer.setEnabled(False)
            writer.deleteLater()
            timeout.stop()
            timeout.deleteLater()
            os.close(fd)

        def write(*_):
            nonlocal payload
            try:
                payload = payload[os.write(fd, payload[:65536]):]
            except BlockingIOError:
                return
            except OSError:
                finish()
                return
            if not payload:
                finish()
                if delivered:
                    delivered(obj, mime)
        writer.activated.connect(write)
        timeout = QTimer(writer)
        timeout.setSingleShot(True)
        timeout.timeout.connect(finish)
        timeout.start(5000)

    def cancelled(self, obj):
        marshal(obj, 1, None, 1, 1)
        self.sources.pop(obj, None)
        self.listeners.pop(obj, None)

    def synchronize(self, done):
        sync = marshal(self.display, 0, C.byref(callback_interface), 1, 0, P())

        def synced(obj, _serial):
            proxy_destroy(obj)
            self.listeners.pop(obj, None)
            done()
        self.listen(sync, [((U,), synced)])
        flush(self.display)
