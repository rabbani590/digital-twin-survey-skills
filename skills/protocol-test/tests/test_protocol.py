"""Tests of the read-only protocol tool, on the loopback address only.

    python3 -m unittest discover -s tests

The frames of the published Modbus examples are checked byte by byte. The interoperability tests use other people's
libraries as simulated devices (pymodbus, bacpypes3, amqtt, asyncua) and are skipped when these are not installed.
"""
import asyncio
import datetime as dt
import importlib.util
import json
import pathlib
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import unittest

import openpyxl

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import connection_list as cl
import decode as dc
import read_devices as rd
import wire

SURVEY = {
    "project": {"name": "Example Works", "site": "Example Works", "example": True}, "floors": [{"id": "G", "name": "Ground"}], "zones": [{"id": "Z", "floor": "G", "name": "Plant room"}],
    "assets": [{"tag": "FAP-1", "name": "Fire alarm panel", "type": "fire alarm panel", "system": "other", "zone": "Z"}],
    "panels": [{"tag": "GW-1", "name": "Gateway", "zone": "Z", "status": "new"}],
    "devices": [
        {"tag": "EM-1", "description": "Energy meter", "system": "electrical", "status": "existing", "zone": "Z", "panel": "GW-1", "protocol": "Modbus TCP", "address": "127.0.0.1"},
        {"tag": "EM-2", "description": "Energy meter", "system": "electrical", "status": "new", "zone": "Z", "panel": "GW-1", "protocol": "Modbus RTU"},
        {"tag": "DDC-9", "description": "Chiller controller", "system": "hvac", "status": "existing", "zone": "Z", "panel": "GW-1", "protocol": "BACnet/IP"},
        {"tag": "FA-1", "description": "Fire alarm interface", "system": "other", "asset": "FAP-1", "status": "existing", "zone": "Z", "panel": "GW-1", "protocol": "Modbus TCP"},
        {"tag": "TH-1", "description": "Room sensor", "system": "air_quality", "status": "new", "zone": "Z", "panel": "GW-1", "protocol": "LoRaWAN"}],
    "points": [
        {"tag": "EM-1.V", "device": "EM-1", "description": "Voltage", "signal": "COMM", "unit": "V", "range": "0-500", "register": "40101", "data_type": "FLOAT32", "byte_order": "low word first"},
        {"tag": "EM-1.E", "device": "EM-1", "description": "Energy", "signal": "COMM", "unit": "kWh"},
        {"tag": "EM-2.V", "device": "EM-2", "description": "Voltage", "signal": "COMM", "unit": "V"},
        {"tag": "DDC-9.T", "device": "DDC-9", "description": "Supply temperature", "signal": "COMM", "unit": "°C", "register": "AI:1"},
        {"tag": "FA-1.S", "device": "FA-1", "description": "Fire alarm", "signal": "COMM", "register": "10001"},
        {"tag": "TH-1.T", "device": "TH-1", "description": "Temperature", "signal": "COMM", "unit": "°C"}]}
OK = {"Site": "Example", "Permission given by": "A. Person, owner", "Permission given on": dt.date.today(), "Valid until": dt.date.today(), "Tested by": "B. Person", "Tested on": "Simulator", "Usual serial master is stopped": "Yes", "Remarks": None}


def device(tag="D", way="Modbus TCP", **more):
    return {**dict.fromkeys(cl.DEVICES), "Device": tag, "Protocol": way, "Connect by": way, "Test allowed": "Yes", "Address": "127.0.0.1", "Test no.": f"COM-{tag}-01", **more}


def point(tag, dev="D", **more):
    return {**dict.fromkeys(cl.POINTS), "Point": tag, "Device": dev, "Test no.": f"SIG-{tag}", **more}


def options(**more):
    return type("O", (), {"pause": .01, "timeout": .6, "listen": 5, "ca": None, **more})()


def test(devices, points, permission=OK, **more):
    """Run the tool on these rows. Returns ({device: line}, {point: judged})."""
    book = {"Permission": permission, "Devices": devices, "Points": points}
    items = rd.plan(book)
    rd.Run(options(**more), say=lambda *_: None).all(items)
    result = json.loads(json.dumps(rd.record(items, book, "2026-01-01T10:00:00"), default=str))
    return {d["device"]: d for d in result["devices"]}, {p["point"]: rd.judge(p, p["way"]) for p in result["points"]}


class Fake:
    """A TCP or UDP device that keeps every byte it gets."""

    def __init__(self, answer, udp=False):
        self.answer, self.got, self.udp = answer, [], udp
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM if udp else socket.SOCK_STREAM)
        self.s.bind(("127.0.0.1", 0))
        self.port = self.s.getsockname()[1]
        udp or self.s.listen(5)
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            while True:
                if self.udp:
                    b, who = self.s.recvfrom(2048)
                    self.got.append(b)
                    for r in self.answer(b):
                        self.s.sendto(r, who)
                else:
                    c, _ = self.s.accept()
                    while b := c.recv(2048):
                        self.got.append(b)
                        for r in self.answer(b):
                            c.sendall(r)
        except OSError:
            pass


def modbus_reply(data):
    return lambda b: [b[:4] + struct.pack(">HB", 3 + len(data), b[6]) + bytes([b[7], len(data)]) + data]


class ReadOnly(unittest.TestCase):
    def test_modbus_can_only_read(self):
        for f in range(256):
            if f in (1, 2, 3, 4):
                self.assertEqual(wire.modbus_question(f, 1, 1)[0], f)
            else:
                with self.assertRaises(ValueError):
                    wire.modbus_question(f, 1, 1)

    def test_bacnet_can_only_ask_one_device(self):
        b = wire.bacnet_question(1, 0, 5, 85)
        self.assertEqual(b, bytes.fromhex("810a001101040005010c0c000000051955"))
        self.assertEqual(b[1], 0x0A)  # unicast, never a broadcast
        for network, mac in ((65535, 1), (0, 1), (5, 255)):
            with self.assertRaises(ValueError):
                wire.bacnet_question(1, 0, 5, 85, network, mac)

    def test_bacnet_through_a_router(self):
        """The question names network 20 and MAC 7. The answer comes back with the source address of that device."""
        value = lambda b: b"\x44" + struct.pack(">f", 21.5)

        def answer(b):
            invoke, body = b[13], b[15:]
            if body[-1] != 85:
                return [bytes.fromhex("810a000f010800140107") + bytes([0x60, invoke, 9])]
            apdu = bytes([0x30, invoke, 12]) + body + b"\x3e" + value(b) + b"\x3f"
            head = bytes.fromhex("010800140107")
            return [struct.pack(">BBH", 0x81, 0x0A, 4 + len(head) + len(apdu)) + head + apdu]
        f = Fake(answer, udp=True)
        d, p = test([device(way="BACnet/IP", Port=f.port, **{"BACnet network": 20, "Unit or MAC": 7})], [point("t", **{"Register, object or topic": "AI:3"})])
        self.assertEqual((d["D"]["state"], p["t"]["value"]), ("Answered", 21.5))
        self.assertTrue(all(b[1] == 0x0A and b[4:10].hex() == "012400140107" and b[14] == wire.READ_PROPERTY for b in f.got))

    def test_mqtt_sends_no_message(self):
        with self.assertRaises(ValueError):
            wire.mqtt_subscribe("site/#", 1)
        self.assertEqual(wire.mqtt_connect("x")[9] & 0x3C, 0)  # no last will
        self.assertNotRegex((SCRIPTS / "wire.py").read_text(), r"0x3[0-9A-F],\s*(?:mqtt|struct)|publish\(")

    def test_no_write_service_in_the_code(self):
        code = "".join((SCRIPTS / f).read_text(encoding="utf-8") for f in ("wire.py", "read_devices.py", "decode.py"))
        for word in ("write_value", "write_register", "write_coil", "set_value", "write_attribute", "call_method", "WriteProperty", "SO_BROADCAST", "who_is", "WhoIs", "DeviceCommunicationControl"):
            self.assertNotIn(word, code)

    def test_every_byte_on_the_line_is_a_read(self):
        f = Fake(modbus_reply(b"\0\1"))
        test([device(Port=f.port)], [point(str(i), **{"Register, object or topic": str(30001 + i), "Data type": "UINT16"}) for i in range(5)])
        self.assertEqual(len(f.got), 5)
        self.assertTrue(all(b[7] == 4 and len(b) == 12 for b in f.got))


class Frames(unittest.TestCase):
    def test_published_examples(self):
        """Examples of the Modbus application protocol V1.1b: function 03 and 04, and the exception answer."""
        self.assertEqual(wire.modbus_question(3, 0x6B, 3).hex(), "03006b0003")
        self.assertEqual(wire.modbus_data(bytes.fromhex("0306022b00000064"), 3, 3).hex(), "022b00000064")
        self.assertEqual(wire.modbus_data(bytes.fromhex("0402000a"), 4, 1).hex(), "000a")
        with self.assertRaises(wire.Refused):
            wire.modbus_data(bytes.fromhex("8302"), 3, 1)
        self.assertEqual(wire.crc16(bytes.fromhex("010300000001")).hex(), "840a")

    def test_wrong_answers_are_not_decoded(self):
        good = modbus_reply(b"\0\1")
        for name, answer in (("unit", lambda b: [good(b)[0][:6] + b"\x09" + good(b)[0][7:]]), ("size", modbus_reply(b"\0\1\0")), ("noise", lambda b: [b"HTTP/1.1 400 Bad Request\r\n"]), ("late", lambda b: [b"\xff\xff" + good(b)[0][2:]])):
            with self.subTest(name):
                f = Fake(answer)
                _, p = test([device(Port=f.port)], [point("a", **{"Register, object or topic": "40001", "Data type": "UINT16"})], timeout=.3)
                self.assertEqual((p["a"]["state"], p["a"]["value"]), ("No answer", None))

    def test_silent_device_is_left_alone(self):
        f = Fake(lambda b: [])
        d, p = test([device(Port=f.port)], [point(str(i), **{"Register, object or topic": "40001", "Data type": "UINT16"}) for i in range(6)], timeout=.1)
        self.assertEqual((len(f.got), d["D"]["state"]), (2, "No answer"))
        self.assertEqual({x["state"] for x in p.values()}, {"No answer"})


class Rules(unittest.TestCase):
    def test_permission(self):
        today = dt.date.today()
        self.assertEqual(rd.permission(OK, today), [])
        for k, v in (("Permission given by", None), ("Valid until", today - dt.timedelta(1)), ("Permission given on", today + dt.timedelta(1)), ("Valid until", "soon"), ("Tested on", "both")):
            self.assertTrue(rd.permission({**OK, k: v}, today), k)

    def test_what_is_never_contacted(self):
        for more, word in (({"Test allowed": None}, "not marked"), ({"Address": "192.168.1.0/24"}, "one IP"), ({"Address": "192.168.1.1-20"}, "one IP"), ({"Address": "192.168.1.255"}, "many devices"), ({"Address": "224.0.0.1"}, "many devices"),
                           ({"Address": "8.8.8.8"}, "public"), ({"Address": "plc.example.com"}, "one IP"), ({"Life safety": "Yes"}, "life-safety"), ({"Unit or MAC": 300}, "unit address")):
            with self.assertRaisesRegex(dc.Open, word):
                rd.settle(device(**more), OK)
        rd.settle(device(**{"Life safety": "Yes", "Life-safety permission": "A. Person, today"}), OK)
        with self.assertRaisesRegex(dc.Open, "master"):
            rd.settle(device(way="RTU over TCP", Port=1, **{"Unit or MAC": 1}), {**OK, "Usual serial master is stopped": None})
        with self.assertRaisesRegex(dc.Open, "1 to 247"):  # unit 0 speaks to the whole bus
            rd.settle(device(way="RTU over TCP", Port=1, **{"Unit or MAC": 0}), OK)

    def test_registers(self):
        for said, f, base, want in (("40071", None, None, (3, 70)), ("30001", None, None, (4, 0)), ("400071", 3, None, (3, 70)), ("100", 3, 0, (3, 100)), ("100", 4, 1, (4, 99)), ("0x10", 3, 0, (3, 16)), ("40001", 3, 0, (3, 40001)), ("40071-40072", None, None, (3, 70))):
            self.assertEqual(dc.register(said, f, base), want, said)
        for said, f, base in (("100", 3, None), ("100", None, 0), ("40071", 4, None), ("", 3, 0), ("abc", 3, 0), ("5", 6, 0), ("0", 3, 1)):
            with self.assertRaises(dc.Open):
                dc.register(said, f, base)

    def test_orders(self):
        raw = struct.pack(">f", 230.5)
        for how, b in (("ABCD", raw), ("low word first", raw[2:] + raw[:2]), ("little endian", raw[::-1]), ("BADC", bytes([raw[1], raw[0], raw[3], raw[2]])), ("high word first, high byte first", raw), ("most significant word first", raw)):
            self.assertEqual(dc.value(b, "FLOAT32", dc.order(how)), 230.5, how)
        with self.assertRaises(dc.Open):
            dc.order("swapped")

    def test_judging(self):
        raw = struct.pack(">f", 230.5)
        p = lambda raw, **row: {"row": point("a", **row), "ask": {"type": "FLOAT32"}, "raw": raw.hex()}
        order = "Word and byte order"
        self.assertEqual(rd.judge(p(raw, **{order: "ABCD"}), "Modbus TCP")["state"], "Read")
        self.assertEqual(rd.judge(p(raw), "Modbus TCP")["state"], "Order open")
        self.assertEqual(rd.judge(p(raw, Range="0-100", **{order: "ABCD"}), "Modbus TCP")["state"], "Outside the range")
        self.assertEqual(rd.judge(p(raw, **{order: "ABCD", "Shown on the device": 231, "Accepted difference": 1}), "Modbus TCP")["state"], "Agrees")
        self.assertEqual(rd.judge(p(raw, **{order: "ABCD", "Shown on the device": 231}), "Modbus TCP")["state"], "Read")  # no limit agreed, so no verdict
        bad = rd.judge(p(raw, **{order: "CDAB", "Shown on the device": 230.5, "Accepted difference": 1}), "Modbus TCP")
        self.assertEqual(bad["state"], "Differs")
        self.assertIn("order 'high word first'", bad["why"])
        self.assertEqual(rd.judge(p(b"\x7f\xc0\0\0", **{order: "ABCD"}), "Modbus TCP")["state"], "Outside the range")


class Kit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = pathlib.Path(self.tmp.name)
        (self.out / "survey.json").write_text(json.dumps(SURVEY), encoding="utf-8")

    def call(self, script, *args):
        r = subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def test_from_survey_to_result(self):
        kit = self.out / "kit"
        code, said = self.call(SCRIPTS / "make_test_kit.py", self.out / "survey.json", kit)
        self.assertEqual(code, 0, said)
        self.assertIn("TH-1", said)
        self.assertNotEqual(self.call(SCRIPTS / "make_test_kit.py", self.out / "survey.json", kit)[0], 0)  # a filled list is never replaced
        book = kit / "connection-list.xlsx"
        got = cl.read(book)
        self.assertTrue(all(d["Test allowed"] is None for d in got["Devices"]))
        self.assertEqual({d["Device"]: d["Life safety"] for d in got["Devices"]}["FA-1"], "Yes")
        tool = kit / "read_devices.py"
        self.assertIn("Nothing was contacted", self.call(tool, book)[1])
        code, said = self.call(tool, book, "--start")
        self.assertNotEqual(code, 0)
        self.assertIn("Permission", said)

        f = Fake(modbus_reply(struct.pack(">f", 231.0)[2:] + struct.pack(">f", 231.0)[:2]))
        wb = openpyxl.load_workbook(book)
        for r in wb["Permission"].iter_rows(min_row=5):
            r[1].value = OK.get(r[0].value)
        for r in wb["Devices"].iter_rows(min_row=5):
            if r[0].value in ("EM-1", "FA-1"):
                r[cl.DEVICES.index("Test allowed")].value, r[cl.DEVICES.index("Address")].value, r[cl.DEVICES.index("Port")].value = "Yes", "127.0.0.1", f.port
        wb.save(book)
        code, said = self.call(tool, book, "--start", "--pause", "0.1")
        self.assertEqual(code, 0, said)
        self.assertIn("simulated", said)
        self.assertEqual(len(f.got), 1)  # the fire alarm interface was allowed, but has no permission of its own
        result = next(kit.glob("protocol-test-*.xlsx"))
        points = {r[0]: r for r in openpyxl.load_workbook(result)["Points"].iter_rows(min_row=4, values_only=True)}
        self.assertEqual(points["EM-1.V"][3:5], ("Read", 231))
        self.assertIn("life-safety", points["FA-1.S"][8])
        text = "\n".join(str(c) for ws in openpyxl.load_workbook(result) for r in ws.iter_rows(values_only=True) for c in r if c)
        self.assertNotRegex(text, r"\bPass(ed)?\b")

        wb = openpyxl.load_workbook(book)
        for r in wb["Points"].iter_rows(min_row=5):
            if r[0].value == "EM-1.V":
                r[cl.POINTS.index("Shown on the device")].value, r[cl.POINTS.index("Accepted difference")].value = 230.8, .5
        wb.save(book)
        code, said = self.call(tool, book, "--compare", next(kit.glob("protocol-test-*.json")))
        self.assertIn("agrees 1", said)
        self.assertEqual(len(f.got), 1)

    def test_mapping_of_the_integration_specification(self):
        design = SCRIPTS.parents[1] / "engineering-design" / "scripts" / "design_documents.py"
        if not design.exists():
            self.skipTest("engineering-design is not beside this skill")
        code, said = self.call(design, self.out / "survey.json", self.out / "design", "--only", "integration")
        self.assertEqual(code, 0, said)
        path = self.out / "design" / "integration-specification.xlsx"
        wb = openpyxl.load_workbook(path)
        ws = wb["Modbus"]
        head = [c.value for c in ws[3]]
        for r in ws.iter_rows(min_row=4):
            if r[0].value == "EM-2.V":
                r[head.index("Register")].value, r[head.index("Function code")].value, r[head.index("Unit address")].value = 5, 4, 7
        wb.save(path)
        code, said = self.call(SCRIPTS / "make_test_kit.py", self.out / "survey.json", self.out / "k2", "--mapping", path)
        self.assertEqual(code, 0, said)
        got = cl.read(self.out / "k2" / "connection-list.xlsx")
        p = next(p for p in got["Points"] if p["Point"] == "EM-2.V")
        self.assertEqual((p["Register, object or topic"], p["Function code or field"]), (5, 4))
        self.assertEqual(next(d for d in got["Devices"] if d["Device"] == "EM-2")["Unit or MAC"], 7)


def have(name):
    return unittest.skipUnless(importlib.util.find_spec(name), f"{name} is not installed")


class Server:
    """An asyncio server in its own thread. 'start' is a coroutine that returns a coroutine function to stop it."""

    def __init__(self, start):
        self.loop, ready, self.error = asyncio.new_event_loop(), threading.Event(), None

        def run():
            asyncio.set_event_loop(self.loop)
            try:
                self.end = self.loop.run_until_complete(start())
            except Exception as e:
                self.error = e
                return
            finally:
                ready.set()
            self.loop.run_forever()
        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        ready.wait(20)
        if self.error:
            raise self.error

    def stop(self):
        asyncio.run_coroutine_threadsafe(self.end(), self.loop).result(10)
        self.loop.call_soon_threadsafe(self.loop.stop)


def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Interoperability(unittest.TestCase):
    """Simulated devices made with other people's libraries. This is not a test on real equipment."""

    def modbus(self, framer, **more):
        from pymodbus.framer import FramerType
        from pymodbus.server import ModbusTcpServer
        from pymodbus.simulator import DataType, SimData, SimDevice
        port = free_port()

        async def start():
            holding = [SimData(100, values=231.5, datatype=DataType.FLOAT32), SimData(102, values=-125, datatype=DataType.INT16), SimData(103, values=123456, datatype=DataType.UINT32)]
            unit = SimDevice(7, simdata=([SimData(0, values=[True] * 16, datatype=DataType.BITS)], [SimData(0, values=[True] * 16, datatype=DataType.BITS)], holding, [SimData(0, values=77, datatype=DataType.INT16)]))
            s = ModbusTcpServer(unit, framer=FramerType(framer), address=("127.0.0.1", port))
            await s.serve_forever(background=True)
            return s.shutdown
        server = Server(start)
        self.addCleanup(server.stop)
        return port

    def check_modbus(self, way, port, **more):
        r, t, s, o = "Register, object or topic", "Data type", "Scale", "Word and byte order"
        d, p = test([device(way=way, Port=port, **{"Unit or MAC": 7, **more})], [point("v", **{r: "40101", t: "FLOAT32", o: "ABCD"}), point("t", **{r: "40103", t: "INT16", s: "0.1"}), point("e", **{r: "40104", t: "UINT32", o: "ABCD"}),
                                                                                 point("i", **{r: "30001", t: "INT16"}), point("none", **{r: "49000", t: "INT16"})])
        self.assertEqual(d["D"]["state"], "Answered")
        self.assertEqual({k: x["value"] for k, x in p.items()}, {"v": 231.5, "t": -12.5, "e": 123456, "i": 77, "none": None})
        self.assertEqual(p["none"]["state"], "Refused")

    @have("pymodbus")
    def test_modbus_tcp(self):
        self.check_modbus("Modbus TCP", self.modbus("socket"))

    @have("pymodbus")
    def test_modbus_rtu_frames(self):
        self.check_modbus("RTU over TCP", self.modbus("rtu"))

    @have("pymodbus")
    @have("serial")
    @unittest.skipUnless(sys.platform.startswith("linux"), "needs a Linux pseudo terminal")
    def test_modbus_on_a_serial_port(self):
        """A pseudo terminal in place of the RS-485 line, joined to the RTU and ASCII simulators."""
        import os
        import pty
        import tty
        for way, framer in (("Modbus RTU", "rtu"), ("Modbus ASCII", "ascii")):
            with self.subTest(way):
                master, slave = pty.openpty()
                tty.setraw(slave)
                s = socket.create_connection(("127.0.0.1", self.modbus(framer)))

                def pump(read, write):
                    try:
                        while b := read():
                            write(b)
                    except OSError:
                        pass
                threading.Thread(target=pump, args=(lambda: os.read(master, 512), s.sendall), daemon=True).start()
                threading.Thread(target=pump, args=(lambda: s.recv(512), lambda b: os.write(master, b)), daemon=True).start()
                self.check_modbus(way, None, Address=os.ttyname(slave), Speed=9600, Parity="None", **{"Stop bits": 1})
                s.close()

    @have("bacpypes3")
    def test_bacnet_ip(self):
        from bacpypes3.ipv4.app import NormalApplication
        from bacpypes3.local.analog import AnalogInputObject
        from bacpypes3.local.binary import BinaryInputObject
        from bacpypes3.local.device import DeviceObject
        from bacpypes3.pdu import IPv4Address
        port = free_port(socket.SOCK_DGRAM)

        async def start():
            app = NormalApplication(DeviceObject(objectIdentifier=("device", 1234), objectName="AHU controller", vendorIdentifier=999, modelName="SIM-1"), IPv4Address(f"127.0.0.1:{port}"))
            app.add_object(AnalogInputObject(objectIdentifier=("analog-input", 1), objectName="Supply", presentValue=16.5, units="degreesCelsius", statusFlags=[0, 0, 0, 0], eventState="normal", outOfService=False, covIncrement=1.0))
            app.add_object(BinaryInputObject(objectIdentifier=("binary-input", 2), objectName="Run", presentValue="active", statusFlags=[0, 0, 0, 1], eventState="normal", outOfService=True, polarity="normal"))

            async def end():
                app.close()
            return end
        server = Server(start)
        self.addCleanup(server.stop)
        r = "Register, object or topic"
        rows = [point("t", Unit="°C", **{r: "AI:1"}), point("f", Unit="Pa", **{r: "analog input 1"}), point("run", **{r: "BI:2"}), point("none", **{r: "AI:9"})]
        d, p = test([device(way="BACnet/IP", Port=port, **{"BACnet instance": 1234})], rows)
        self.assertEqual((d["D"]["about"]["BACnet instance"], d["D"]["about"]["Model"]), (1234, "SIM-1"))
        self.assertEqual((p["t"]["value"], p["t"]["why"], p["run"]["value"], p["none"]["state"]), (16.5, "", 1, "Refused"))
        self.assertIn("unit on the device is °C", p["f"]["why"])
        self.assertIn("out of service", p["run"]["why"])
        d, p = test([device(way="BACnet/IP", Port=port, **{"BACnet instance": 5})], rows)
        self.assertIn("no such object", d["D"]["why"])
        d, p = test([device(way="BACnet/IP", Port=port)], rows)
        self.assertEqual((d["D"]["state"], p["t"]["value"]), ("Answered", 16.5))

    @have("amqtt")
    def test_mqtt(self):
        from amqtt.broker import Broker
        port = free_port()

        async def start():
            b = Broker({"listeners": {"default": {"type": "tcp", "bind": f"127.0.0.1:{port}"}}, "plugins": {"amqtt.plugins.authentication.AnonymousAuthPlugin": {"allow_anonymous": True}}})
            await b.start()
            from amqtt.client import MQTTClient
            c = MQTTClient()
            await c.connect(f"mqtt://127.0.0.1:{port}/")
            await c.publish("site/em1", b'{"data": {"kwh": 512.5}}', retain=True)
            await c.disconnect()
            return b.shutdown
        server = Server(start)
        self.addCleanup(server.stop)
        link, r, f = rd.settle, "Register, object or topic", "Function code or field"
        # Port 1883 means no encryption. The simulated broker has another port, so the test says it here
        real = rd.wire.mqtt_listen
        rd.wire.mqtt_listen = lambda *a: real(*a[:6], False, *a[7:])
        self.addCleanup(setattr, rd.wire, "mqtt_listen", real)
        d, p = test([device(way="MQTT", Port=port)], [point("e", **{r: "site/em1", f: "data.kwh"}), point("x", **{r: "site/em1", f: "data.no"}), point("q", **{r: "site/none"})], listen=3)
        self.assertEqual((d["D"]["state"], p["e"]["value"], p["x"]["state"], p["q"]["state"]), ("Answered", 512.5, "Refused", "No answer"))
        self.assertIn("age is not known", p["e"]["why"])

    @have("amqtt")
    @unittest.skipUnless(shutil.which("openssl"), "openssl is not installed")
    def test_mqtt_encrypted(self):
        """The certificate of the broker is checked, and a login travels only over the encrypted link."""
        from amqtt.broker import Broker
        port, tmp = free_port(), tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cert, key = f"{tmp.name}/c.pem", f"{tmp.name}/k.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert, "-days", "2", "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1"], check=True, capture_output=True)

        async def start():
            b = Broker({"listeners": {"default": {"type": "tcp", "bind": f"127.0.0.1:{port}", "ssl": True, "certfile": cert, "keyfile": key}}, "plugins": {"amqtt.plugins.authentication.AnonymousAuthPlugin": {"allow_anonymous": True}}})
            await b.start()
            return b.shutdown
        server = Server(start)
        self.addCleanup(server.stop)
        with self.assertRaisesRegex(wire.Refused, "certificate|self-signed|self signed"):
            wire.mqtt_listen("127.0.0.1", port, ["a/b"], 1)
        got = wire.mqtt_listen("127.0.0.1", port, ["a/b"], 1, "user", "secret", True, cert)
        self.assertIsInstance(got["a/b"], wire.Silent)  # connected and subscribed; nobody sent a message
        d, _ = test([device(way="MQTT", Port=1883, **{"User name": "user"})], [point("a", **{"Register, object or topic": "a/b"})])
        self.assertIn("unencrypted", d["D"]["why"])

    @have("asyncua")
    def test_opc_ua(self):
        from asyncua import Server as UaServer, ua
        port = free_port()

        async def start():
            s = UaServer()
            await s.init()
            s.set_endpoint(f"opc.tcp://127.0.0.1:{port}/sim")
            n = await s.register_namespace("http://example.com/sim")
            await s.nodes.objects.add_variable_with_id(ua.NodeId("EM1.kW", n), ua.QualifiedName("kW", n), ua.Variant(42.5, ua.VariantType.Double))
            await s.start()
            return s.stop
        server = Server(start)
        self.addCleanup(server.stop)
        r = "Register, object or topic"
        d, p = test([device(way="OPC UA", Address=f"opc.tcp://127.0.0.1:{port}/sim")], [point("p", **{r: "ns=2;s=EM1.kW"}), point("none", **{r: "ns=2;s=Nothing"})], timeout=4)
        self.assertEqual((d["D"]["state"], p["p"]["value"], p["none"]["state"]), ("Answered", 42.5, "Refused"))


if __name__ == "__main__":
    unittest.main()
