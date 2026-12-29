"""Read-only clients for Modbus, BACnet/IP, MQTT and OPC UA. Standard library, plus pyserial for a serial port and asyncua for OPC UA.

This file can only ask. It holds no function that changes a value, a setting or a clock, no search for devices and no broadcast:
Modbus function codes 1 to 4, the BACnet service ReadProperty, MQTT subscribe to exact topics, and OPC UA read.
Tests compare every byte that is sent with this list.
"""
import asyncio
import os
import socket
import ssl
import struct
import time

MODBUS_READS = {1: "coil", 2: "discrete input", 3: "holding register", 4: "input register"}
MODBUS_ERRORS = {1: "function not supported by the device", 2: "the device has no such register", 3: "the device does not accept this number of registers", 4: "fault inside the device",
                 5: "the device needs more time", 6: "the device is busy", 8: "memory error in the device", 10: "the gateway has no path to the device", 11: "the device behind the gateway does not answer"}
READ_PROPERTY = 12
ANY_INSTANCE = 4194303
BACNET_ERRORS = {(1, 31): "the device has no such object", (2, 32): "the object has no such property", (2, 27): "the property cannot be read"}


class Silent(Exception):
    """Nobody answered in time."""


class Refused(Exception):
    """The device answered, but with an error."""


class Unusable(Exception):
    """An answer that does not fit the question. It is never decoded."""


# ---------------------------------------------------------------- Modbus

def modbus_question(function, address, count):
    if function not in MODBUS_READS:
        raise ValueError(f"function code {function} is not a read function")
    if not 0 <= address <= 65535 or not 1 <= count <= 4:
        raise ValueError("register address or number of registers out of range")
    return struct.pack(">BHH", function, address, count)


def modbus_data(pdu, function, count):
    """The data bytes of an answer."""
    if len(pdu) >= 2 and pdu[0] == function | 0x80:
        text = f"{MODBUS_ERRORS.get(pdu[1], 'error')} (Modbus exception {pdu[1]})"
        raise Silent(text) if pdu[1] in (10, 11) else Refused(text)
    size = (count + 7) // 8 if function in (1, 2) else 2 * count
    if len(pdu) != size + 2 or pdu[0] != function or pdu[1] != size:
        raise Unusable("the answer does not fit the question")
    return pdu[2:]


def crc16(data):
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = crc >> 1 ^ 0xA001 if crc & 1 else crc >> 1
    return struct.pack("<H", crc)


def lrc(data):
    return -sum(data) & 0xFF


class SocketLine:
    """A TCP connection with the read and write of a serial port."""

    def __init__(self, host, port, timeout):
        try:
            self.s = socket.create_connection((host, port), timeout)
        except OSError as e:
            raise Silent(f"no connection to port {port}: {e.strerror or e}") from None
        self.timeout = timeout

    def read(self, n):
        """n bytes, or fewer when the time is over."""
        out, end = b"", time.monotonic() + self.timeout
        while len(out) < n and time.monotonic() < end:
            self.s.settimeout(max(.01, end - time.monotonic()))
            try:
                part = self.s.recv(n - len(out))
            except socket.timeout:
                break
            except OSError as e:
                raise Silent(f"connection lost: {e.strerror or e}") from None
            if not part:
                raise Silent("the device closed the connection")
            out += part
        return out

    def write(self, data):
        try:
            self.s.sendall(data)
        except OSError as e:
            raise Silent(f"connection lost: {e.strerror or e}") from None

    def clear(self):
        self.s.setblocking(False)
        try:
            while self.s.recv(4096):
                pass
        except OSError:
            pass

    def close(self):
        self.s.close()


class SerialLine:
    def __init__(self, port, speed, parity, stop, timeout, bits=8):
        try:
            import serial
        except ImportError:
            raise Unusable("pyserial is needed for a serial port: pip install pyserial") from None
        try:
            self.s = serial.Serial(port, speed, bits, {"none": "N", "even": "E", "odd": "O"}[parity], stop, timeout=timeout)
        except (serial.SerialException, ValueError) as e:
            raise Unusable(f"serial port {port} cannot be opened: {e}") from None
        self.read, self.write, self.clear, self.close = self.s.read, self.s.write, self.s.reset_input_buffer, self.s.close


class ModbusTCP:
    def __init__(self, host, port, timeout):
        self.line, self.n = SocketLine(host, port, timeout), 0

    def read(self, unit, function, address, count):
        ask = modbus_question(function, address, count)
        self.n = self.n % 65535 + 1
        self.line.write(struct.pack(">HHHB", self.n, 0, len(ask) + 1, unit) + ask)
        for _ in range(5):  # a late answer to an earlier question is passed over
            head = self.line.read(7)
            if len(head) < 7:
                raise Silent("no answer in time")
            n, protocol, size, who = struct.unpack(">HHHB", head)
            if protocol or not 2 <= size <= 254:
                raise Unusable("this is not a Modbus TCP answer")
            body = self.line.read(size - 1)
            if len(body) < size - 1:
                raise Silent("the answer broke off")
            if n == self.n:
                if who != unit:
                    raise Unusable(f"unit {who} answered instead of {unit}")
                return modbus_data(body, function, count)
        raise Unusable("only answers to other questions came back")

    def close(self):
        self.line.close()


class ModbusRTU:
    """RTU frames on a serial port, or on a converter that passes the bytes through."""

    def __init__(self, line):
        self.line = line

    def read(self, unit, function, address, count):
        ask = bytes([unit]) + modbus_question(function, address, count)
        self.line.clear()
        self.line.write(ask + crc16(ask))
        got = self.line.read(3)
        if len(got) < 3:
            raise Silent("no answer in time" if not got else "the answer broke off")
        got += self.line.read(2 if got[1] & 0x80 else min(got[2], 252) + 2)
        if crc16(got[:-2]) != got[-2:]:
            raise Unusable("checksum wrong. Check speed, parity, wiring, and that no other master is active")
        if got[0] != unit:
            raise Unusable(f"unit {got[0]} answered instead of {unit}")
        return modbus_data(got[1:-2], function, count)

    def close(self):
        self.line.close()


class ModbusASCII(ModbusRTU):
    def read(self, unit, function, address, count):
        ask = bytes([unit]) + modbus_question(function, address, count)
        self.line.clear()
        self.line.write(b":" + (ask + bytes([lrc(ask)])).hex().upper().encode() + b"\r\n")
        got = b""
        while not got.endswith(b"\r\n") and len(got) < 520:
            part = self.line.read(1)
            if not part:
                raise Silent("no answer in time" if not got else "the answer broke off")
            got += part
        try:
            raw = bytes.fromhex(got[got.rindex(b":") + 1:-2].decode("ascii"))
        except ValueError:
            raise Unusable("this is not a Modbus ASCII answer") from None
        if len(raw) < 4 or lrc(raw[:-1]) != raw[-1]:
            raise Unusable("checksum wrong. Check speed, parity and wiring")
        if raw[0] != unit:
            raise Unusable(f"unit {raw[0]} answered instead of {unit}")
        return modbus_data(raw[1:-1], function, count)


# ---------------------------------------------------------------- BACnet

def bacnet_question(invoke, kind, number, prop, network=None, mac=None):
    """A ReadProperty request to one address. With a network and MAC address it goes through a BACnet router."""
    if not 0 <= kind <= 1023 or not 0 <= number <= ANY_INSTANCE or not 0 <= prop <= 65535:
        raise ValueError("BACnet object or property out of range")
    route = b""
    if network is not None:
        if not 1 <= network <= 65534 or not 0 <= mac <= 254:  # 65535, and an address of length 0, would be a broadcast
            raise ValueError("BACnet network must be 1 to 65534 and the MAC address 0 to 254")
        route = struct.pack(">HBB", network, 1, mac)
    npdu = bytes([1, 0x24 if route else 0x04]) + route + (b"\xff" if route else b"")
    p = bytes([0x19, prop]) if prop < 256 else struct.pack(">BH", 0x1A, prop)
    apdu = bytes([0x00, 0x05, invoke, READ_PROPERTY, 0x0C]) + struct.pack(">I", kind << 22 | number) + p
    return struct.pack(">BBH", 0x81, 0x0A, 4 + len(npdu) + len(apdu)) + npdu + apdu


def bacnet_value(b):
    """The first application value: number, text, bool, (object type, number) or list of bits."""
    tag, size, i = b[0] >> 4, b[0] & 7, 1
    if b[0] & 8 or b[0] >> 4 == 15:
        raise Unusable("a value of a kind that this tool does not read")
    if tag == 1:
        return bool(size)
    if size == 5:
        size, i = b[1], 2
        if size == 254:
            size, i = struct.unpack(">H", b[2:4])[0], 4
    d = b[i:i + size]
    if len(d) < size:
        raise Unusable("the answer broke off")
    if tag == 0:
        return None
    if tag in (2, 9):
        return int.from_bytes(d, "big")
    if tag == 3:
        return int.from_bytes(d, "big", signed=True)
    if tag in (4, 5):
        return struct.unpack(">f" if tag == 4 else ">d", d)[0]
    if tag == 7:
        return d[1:].decode({0: "utf-8", 4: "utf-16-be", 5: "latin-1"}.get(d[0], "utf-8"), "replace")
    if tag == 8:
        bits = "".join(f"{x:08b}" for x in d[1:])
        return [x == "1" for x in bits[:len(bits) - d[0]]]
    if tag == 12:
        n = int.from_bytes(d, "big")
        return n >> 22, n & 0x3FFFFF
    raise Unusable("a value of a kind that this tool does not read")


class BACnet:
    def __init__(self, host, port, timeout):
        self.s, self.timeout, self.n = socket.socket(socket.AF_INET, socket.SOCK_DGRAM), timeout, 0
        try:
            self.s.connect((host, port))  # answers from other addresses are not taken
        except OSError as e:
            raise Silent(f"no way to the address: {e.strerror or e}") from None

    def read(self, kind, number, prop, network=None, mac=None):
        self.n = (self.n + 1) % 256
        end = time.monotonic() + self.timeout
        try:
            self.s.send(bacnet_question(self.n, kind, number, prop, network, mac))
            while time.monotonic() < end:
                self.s.settimeout(max(.01, end - time.monotonic()))
                try:
                    out = self.answer(self.s.recv(2048), kind, number, prop)
                except (IndexError, struct.error):
                    raise Unusable("the answer broke off") from None
                if out:
                    return out[0]
        except socket.timeout:
            pass
        except OSError as e:
            raise Silent(f"no answer: {e.strerror or e}") from None
        raise Silent("no answer in time")

    def answer(self, b, kind, number, prop):
        """(value,) of our question, or None for a message that is not for us."""
        if b[0] != 0x81 or b[1] not in (0x0A, 0x04):
            return None
        b = b[4:] if b[1] == 0x0A else b[10:]
        control, i = b[1], 2
        if control & 0x20:
            i += 3 + b[i + 2]
        if control & 0x08:
            i += 3 + b[i + 2]
        i += 1 if control & 0x20 else 0
        if control & 0x80:
            if b[i] == 3:  # Reject-Message-To-Network
                raise Refused("the BACnet router does not know this network number")
            return None
        a = b[i:]
        what = a[0] >> 4
        if what not in (3, 5, 6, 7) or a[1] != self.n:
            return None
        if what == 5:
            kinds = (a[4], a[6]) if a[3] >> 4 == 9 and a[5] >> 4 == 9 else None
            raise Refused(BACNET_ERRORS.get(kinds, f"BACnet error {kinds}" if kinds else "BACnet error"))
        if what in (6, 7):
            raise Refused(f"the device {'rejected' if what == 6 else 'aborted'} the question (reason {a[2]})")
        if a[0] & 0x08:
            raise Unusable("the answer comes in parts, which this tool does not read")
        want = b"\x0c" + struct.pack(">I", kind << 22 | number)
        # The wildcard instance is answered with the real one
        if a[2] != READ_PROPERTY or a[3:8] != want and number != ANY_INSTANCE:
            raise Unusable("the answer does not fit the question")
        j = 8 + 1 + (a[8] & 7)
        if int.from_bytes(a[9:j], "big") != prop or a[j] != 0x3E:
            raise Unusable("the answer does not fit the question")
        return (bacnet_value(a[j + 1:]),)

    def close(self):
        self.s.close()


# ---------------------------------------------------------------- MQTT 3.1.1

def mqtt_text(t):
    b = t.encode("utf-8")
    return struct.pack(">H", len(b)) + b


def mqtt_packet(first, body):
    n, size = len(body), b""
    while True:
        n, low = n >> 7, n & 127
        size += bytes([low | (128 if n else 0)])
        if not n:
            return bytes([first]) + size + body


def mqtt_connect(client, user=None, password=None):
    """A clean session with no last will, so that nothing is left at the broker or sent to others."""
    flags = 0x02 | (0x80 if user else 0) | (0x40 if user and password else 0)
    body = mqtt_text("MQTT") + bytes([4, flags]) + struct.pack(">H", 60) + mqtt_text(client)
    return mqtt_packet(0x10, body + (mqtt_text(user) if user else b"") + (mqtt_text(password) if user and password else b""))


def mqtt_subscribe(topic, number):
    if not topic or any(c in topic for c in "+#\0"):
        raise ValueError("write the exact topic, without + or #")
    return mqtt_packet(0x82, struct.pack(">H", number) + mqtt_text(topic) + b"\0")


def mqtt_listen(host, port, topics, seconds, user=None, password=None, tls=True, ca=None, timeout=5, limit=262144):
    """{topic: (message, was it stored at the broker) or an exception}. Listens until each topic has one message or the time is over."""
    questions = {i: mqtt_subscribe(t, i) for i, t in enumerate(topics, 1)}
    line = SocketLine(host, port, timeout)
    if tls:
        try:
            line.s = ssl.create_default_context(cafile=ca).wrap_socket(line.s, server_hostname=host)
        except (OSError, ValueError) as e:
            line.close()
            raise Refused(f"no encrypted connection: {getattr(e, 'verify_message', '') or e}") from None

    def packet():
        first = line.read(1)
        if not first:
            return None, b""
        size = shift = 0
        while True:
            b = line.read(1)
            if not b or shift > 21:
                raise Unusable("this is not an MQTT broker")
            size, shift = size | (b[0] & 127) << shift, shift + 7
            if b[0] < 128:
                break
        if size > limit:
            raise Unusable("a message is larger than this tool accepts")
        body = line.read(size)
        if len(body) < size:
            raise Silent("the message broke off")
        return first[0], body

    try:
        line.write(mqtt_connect("site-test-" + os.urandom(5).hex(), user, password))
        kind, body = packet()
        if kind is None:
            raise Silent("the broker does not answer")
        if kind != 0x20 or len(body) != 2:
            raise Unusable("this is not an MQTT broker")
        if body[1]:
            raise Refused({4: "user name or password is wrong", 5: "this user has no right to connect"}.get(body[1], f"the broker refused the connection (code {body[1]})"))
        for q in questions.values():
            line.write(q)
        out, end, ping = {}, time.monotonic() + seconds, time.monotonic() + 30
        line.timeout = 1
        while len(out) < len(topics) and time.monotonic() < end:
            if time.monotonic() > ping:
                line.write(b"\xc0\0")
                ping += 30
            kind, body = packet()
            if kind is None:
                continue
            if kind >> 4 == 9:
                n = struct.unpack(">H", body[:2])[0]
                if body[2] & 0x80 and n in questions:
                    out[topics[n - 1]] = Refused("this user has no right to read the topic")
            elif kind >> 4 == 3:
                n = struct.unpack(">H", body[:2])[0]
                topic, rest = body[2:2 + n].decode("utf-8", "replace"), body[2 + n + (2 if kind & 6 else 0):]
                if topic in topics:
                    out.setdefault(topic, (rest, bool(kind & 1)))
        try:
            line.write(b"\xe0\0")
        except Silent:
            pass
        return {t: out.get(t) or Silent(f"no message in {seconds:g} s") for t in topics}
    finally:
        line.close()


# ---------------------------------------------------------------- OPC UA

def opcua_read(url, nodes, timeout, pause):
    """{node: (value, status, time of the value) or an exception}. Without a login and without encryption."""
    try:
        from asyncua import Client, ua
    except ImportError:
        raise Unusable("asyncua is needed for OPC UA: pip install asyncua") from None

    async def run():
        out, client = {}, Client(url, timeout=timeout)
        try:
            await client.connect()
        except (OSError, asyncio.TimeoutError) as e:
            raise Silent(f"no connection: {e or 'no answer in time'}") from None
        except ua.UaError as e:
            raise Refused(f"the server refused a connection without login and certificate ({type(e).__name__}). Test it by hand with the maker's tool") from None
        try:
            for n in nodes:
                await asyncio.sleep(pause)
                try:
                    v = await client.get_node(ua.NodeId.from_string(n)).read_data_value(raise_on_bad_status=False)
                    code = v.StatusCode
                    out[n] = Refused(f"status {code.name}") if code and code.is_bad() else (v.Value.Value if v.Value else None, code.name if code else "", v.SourceTimestamp)
                except asyncio.TimeoutError:
                    out[n] = Silent("no answer in time")
                except (ua.UaError, ValueError) as e:
                    out[n] = Refused(str(e) or type(e).__name__)
        finally:
            try:
                await client.disconnect()
            except Exception:  # the values are already read
                pass
        return out
    return asyncio.run(run())
