"""Run: python3 -m unittest discover -s tests   (from the skill folder). All sites and figures are invented."""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

import openpyxl

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import engineering as en  # noqa: E402
import survey_common as sc  # noqa: E402


def dev(tag, protocol="Modbus RTU", **kw):
    return {"tag": tag, "description": "Water flow meter", "system": "water", "zone": "Z", "panel": "GW-1", "status": "new", "protocol": protocol, **kw}


def survey(devices, points=None, panels=None, **kw):
    d = {"project": {"name": "T"}, "design": {}, "floors": [{"id": "G"}], "zones": [{"id": "Z", "floor": "G"}],
         "panels": panels or [{"tag": "GW-1", "zone": "Z", "status": "new"}], "devices": devices,
         "points": points if points is not None else [{"tag": f"{x['tag']}.V", "device": x["tag"], "signal": "COMM"} for x in devices], **kw}
    for k in sc.LISTS:
        d.setdefault(k, [])
    return d


class Engineering(unittest.TestCase):
    def test_every_protocol_of_the_pack_is_known(self):
        for text, want in (("BACnet/IP", ["BACnet/IP"]), ("bacnet ip", ["BACnet/IP"]), ("BACnet MSTP", ["BACnet MS/TP"]), ("Modbus RTU over RS-485", ["Modbus RTU"]), ("Modbus-ASCII", ["Modbus ASCII"]),
                           ("Modbus TCP/IP", ["Modbus TCP"]), ("OPC UA", ["OPC UA"]), ("MQTT over 4G", ["MQTT"]), ("LoRaWAN", ["LoRaWAN"]), ("EnOcean", ["EnOcean"]),
                           ("Modbus", ["Modbus, type not stated"]), ("Modbus RTU, BACnet/IP", ["BACnet/IP", "Modbus RTU"]), ("Modbus RTU / BACnet IP", ["Modbus RTU", "BACnet/IP"]), ("Modbus RTU and BACnet", ["Modbus RTU", "BACnet, type not stated"]),
                           ("4-20 mA", []), (None, [])):
            self.assertEqual(sorted(en.protocols_in(text)), sorted(want), text)

    def test_trunk_boundary_and_separate_trunks(self):
        self.assertEqual([en.trunks(n, 20) for n in (0, 1, 25, 26, 51, 52)], [0, 1, 1, 2, 2, 3])  # 25 x 1.2 = 30, 26 x 1.2 = 31.2
        g, = en.gateways(survey([dev("A"), dev("B", "BACnet MS/TP"), dev("C", "Modbus ASCII"), dev("D", "Modbus TCP"), dev("E", "EnOcean")]))
        self.assertEqual((g["serial_ports"], g["ip_devices"], g["radio_devices"], g["points_with_spare"]), (3, 1, 1, 6))

    def test_reading_time(self):
        self.assertEqual(en.poll_seconds("Modbus RTU", 100), 7.8)  # 100 x (24 x 11 / 9600 + 0.05)
        self.assertEqual(en.poll_seconds("Modbus RTU", 100, 2), 3.9)
        self.assertIsNone(en.poll_seconds("BACnet MS/TP", 100))

    def test_addresses(self):
        row, = en.networks(survey([dev("A", address=5), dev("B", address="5"), dev("C", address=300)]))
        self.assertTrue(any("address 5 is used by A, B" in c for c in row["checks"]))
        self.assertTrue(any("'300' is outside 1 to 247" in c for c in row["checks"]))
        got = en.device_addresses(survey([dev("A", address=1), dev("B"), dev("C")]))
        self.assertEqual([got[t] for t in "ABC"], [("1", "Given in the survey"), ("2", "Proposed"), ("3", "Proposed")])
        got = en.device_addresses(survey([dev("OLD", status="existing"), dev("B")]))
        self.assertEqual(got["B"], ("", "Read the existing addresses first"))  # the old meter may already use it

    def test_long_runs(self):
        run = lambda m: {"type": "x", "length_m": m}
        row, = en.networks(survey([dev("A", cable=run(600)), dev("B", cable=run(500))]))
        self.assertTrue(any("above 1000 m" in c for c in row["checks"]))
        row, = en.networks(survey([dev("A", "Modbus TCP", cable=run(101)), dev("B", "Modbus TCP", cable=run(100))]))
        self.assertEqual(len([c for c in row["checks"] if "above 100 m: A." in c]), 1)

    def test_meters_behind_a_converter(self):
        d = survey([dev("M1"), dev("M2"), dev("BR", "LoRaWAN", description="Modbus to LoRaWAN bridge", reads=["M1", "M2"]),
                    dev("P1", None), dev("P2", None), dev("PC1", "LoRaWAN", description="Pulse counter", reads=["P1"]), dev("PC2", "LoRaWAN", description="Pulse counter", reads=["P2"])],
                   [{"tag": f"{t}.V", "device": t, "signal": "COMM"} for t in ("M1", "M2", "P1", "P2")])
        rows = {(r["protocol"], r["read_through"]): r for r in en.networks(d)}
        self.assertEqual(rows["Modbus RTU", "BR"]["devices"], ["M1", "M2"])
        self.assertEqual(rows["Pulse", "PC1, PC2"]["devices"], ["P1", "P2"])
        g, = en.gateways(d)
        self.assertEqual((g["serial_ports"], g["radio_devices"], g["points"]), (0, 3, 4))  # the gateway hears three radios and no bus

    def test_panel_that_does_not_list_the_protocol(self):
        state = lambda **p: en.gateways(survey([dev("A")], panels=[{"tag": "GW-1", "zone": "Z", "status": "new", **p}]))[0]["protocols"]["Modbus RTU"]
        self.assertEqual(state(), "To confirm")
        self.assertEqual(state(protocol="BACnet/IP, Modbus RTU"), "Listed")
        self.assertEqual(state(spec="Reads Modbus RTU"), "Listed")
        self.assertEqual(state(protocol="BACnet/IP"), "Not listed")
        self.assertEqual(state(protocol="Modbus"), "To confirm")

    def test_uneven_trunks(self):
        self.assertEqual(en.busiest([100, 1, 1], 2), 100)  # one meter cannot be split over two trunks
        self.assertEqual(en.busiest([2] * 40, 2), 40)
        devices = [dev(f"M{i}") for i in range(30)]
        points = [{"tag": f"M0.{i}", "device": "M0", "signal": "COMM"} for i in range(100)] + [{"tag": f"M{i}.V", "device": f"M{i}", "signal": "COMM"} for i in range(1, 30)]
        row, = en.networks(survey(devices, points))
        self.assertEqual((row["trunks"], row["busiest_points"], row["read_seconds"]), (2, 100, 7.8))

    def test_one_ip_address_on_two_protocols(self):
        rows = en.networks(survey([dev("A", "Modbus TCP", address="192.0.2.5"), dev("B", "BACnet/IP", address="192.0.2.5"), dev("C", "OPC UA", address="192.0.2.6")]))
        self.assertEqual([c for r in rows for c in r["checks"]], ["A, B have the same network address. Correct only when one gateway serves them all"])

    def test_two_protocols_on_one_device_are_reported(self):
        row, = en.networks(survey([dev("A", "Modbus RTU, BACnet/IP")]))
        self.assertEqual((row["protocol"], len(row["checks"])), ("Modbus RTU", 1))
        self.assertIn("Record only the one", row["checks"][0])

    def test_converter_counts_once_for_the_controller(self):
        d = survey([dev("M1"), dev("M2"), dev("M3"), dev("BR", "LoRaWAN", description="Modbus to LoRaWAN bridge", reads=["M1", "M2", "M3"])])
        need, = en.gateways(d)
        self.assertEqual((need["devices"], need["direct_devices"]), (4, 1))
        self.assertEqual(en.frame_limits({"max_devices": 1}, need), [])

    def test_meter_with_two_readers_is_reported(self):
        d = survey([dev("M1"), dev("X", "LoRaWAN", reads=["M1"]), dev("Y", "LoRaWAN", reads=["M1"])])
        self.assertTrue(any("M1: read by X and Y" in w for w in sc.check(d)[1]))

    def test_mains_load_stays_off_the_panel_supply(self):
        self.assertEqual(en.load_of(dev("A", spec="230 V AC", power_w=15))[0], 0)
        self.assertEqual(en.load_of(dev("A", description="Energy meter", system="electrical", power_w=5))[0], 0)
        self.assertEqual(en.load_of(dev("A", description="Energy meter", spec="24 V DC supply", power_w=5))[0], 5)

    def test_loads_are_never_guessed(self):
        load = lambda **kw: en.load_of(dev("A", None, **kw))
        self.assertIsNone(load()[0])
        self.assertEqual(load(power_w=4)[0], 4)
        self.assertEqual(load(spec="4-20 mA, loop powered")[0], 0.5)
        self.assertIsNone(load(description="Temperature transmitter", spec="PT100, 4-20 mA")[0])
        self.assertEqual(load(description="Temperature sensor", spec="PT100")[0], 0)
        self.assertEqual(load(spec="Battery")[0], 0)

    def test_replaced_calculated_and_optional_devices_stay_out(self):
        d = survey([dev("OLD", status="existing"), dev("NEW", replaces="OLD"), dev("SUM", source="calculated"), dev("OPT", scope="optional")])
        self.assertEqual(en.networks(d)[0]["devices"], ["NEW"])

    def book(self, data):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        source = pathlib.Path(tmp.name, "s.json")
        out = self.out = pathlib.Path(tmp.name, "io.xlsx")
        source.write_text(json.dumps(data), encoding="utf-8")
        r = subprocess.run([sys.executable, str(SCRIPTS / "io_summary.py"), str(source), str(out)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return openpyxl.load_workbook(out)

    def test_workbook_and_large_site(self):
        """2,000 invented meters on 20 gateways."""
        devices = [dev(f"FM-{i:04}", panel=f"GW-{i % 20 + 1}") for i in range(1, 2001)]
        points = [{"tag": f"{d['tag']}.{k}", "device": d["tag"], "signal": "COMM"} for d in devices for k in ("V", "F", "T")]
        start = time.time()
        wb = self.book(survey(devices, points, [{"tag": f"GW-{i}", "zone": "Z", "status": "new"} for i in range(1, 21)], design={"poll_seconds": 5}))
        self.assertLess(time.time() - start, 60)
        self.assertEqual(wb["Comm Map"].max_row, 6003)
        self.assertEqual(sum(r[3] for r in wb["Network"].iter_rows(min_row=2, values_only=True)), 6000)
        self.assertEqual(wb["Gateway Sizing"]["B4"].value, 5)
        self.assertEqual(wb["Gateway Sizing"]["D10"].value.replace(" ", ""), "=ROUNDUP(ROUND(C10*(1+$B$3/100),6),0)")
        if not (shutil.which("soffice") or shutil.which("libreoffice")):
            self.skipTest("LibreOffice is not installed, so the formula results were not checked")
        got = openpyxl.load_workbook(self.out, data_only=True)["Gateway Sizing"]
        self.assertEqual(got["D10"].value, 360)  # 100 meters x 3 values x 1.2
        row = next(r for r in got.iter_rows(min_row=30, values_only=True) if str(r[0]).startswith("GW-1,"))
        self.assertEqual(row[1:4], (300, 4, 75))
        self.assertAlmostEqual(row[4], 75 * (24 * 11 / 9600 + .05), places=6)

    def test_survey_without_network_devices(self):
        wb = self.book(survey([dev("A", None)], [{"tag": "A.P", "device": "A", "signal": "DI"}]))
        self.assertFalse({"Network", "Gateway Sizing", "Comm Map"} & set(wb.sheetnames))


if __name__ == "__main__":
    unittest.main()
