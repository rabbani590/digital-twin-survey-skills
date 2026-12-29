---
name: protocol-test
description: Check on site that meters and controllers really answer and match the point map - make a test kit from the survey, read Modbus, BACnet/IP, MQTT and OPC UA devices without ever writing to them, and compare registers, data types, word order, scale and units with the display. Use when someone asks to test Modbus or BACnet communication, validate a register list or point map, find out why a meter shows a wrong value, or check device connectivity before or during commissioning.
---

# Protocol test

Makes a folder for the team's laptop: a connection list in Excel, a read-only test tool and a short guide. The team runs it on the site's control network. You then explain the result.

**Read only, always.** The tool has no function that writes. Never add one, never use another tool to write to a device, and never look for devices that are not on the list. If someone asks for a scan of a network or a login test, say that this skill does not do it.

## Before the visit

1. **Get `survey.json`** with signals. In a package from `full-package` it is `internal/survey-used.json`. The fields are in [references/survey-format.md](references/survey-format.md).
2. **Make the kit.** Add `--mapping` when the integration specification from `engineering-design` holds the registers.

   ```bash
   python3 <skill folder>/scripts/make_test_kit.py survey.json test-kit [--mapping integration-specification.xlsx]
   ```

3. **Read the `CHECK` lines** and say what is open. Registers come from the maker's list for the exact model. Never fill in one from memory or from a similar model.
4. **Say what only people can fill in:** who gave permission and for which days, which devices are allowed, the addresses, and the accepted differences. Never enter a permission or a Yes for the user.

## On site

The team follows `HOW-TO.txt` in the kit. The first command only shows what would be asked:

```bash
python3 read_devices.py connection-list.xlsx
python3 read_devices.py connection-list.xlsx --start --only EM-01
python3 read_devices.py connection-list.xlsx --start
```

Run `--start` yourself only when you work on the laptop at the site, the list is filled in, and the user asks for it in this chat. Your own cloud computer cannot reach a site.

Two warnings to give every time:

- **A serial bus has one master.** A second one disturbs the running plant. The usual master must be off the bus, with the owner's agreement.
- **Some Modbus TCP devices take only one connection.** The usual system may lose its readings during the test.

## After the visit

1. Open the result workbook. Start with the devices that did not answer, then the points.
2. Explain each state from [references/reading-results.md](references/reading-results.md), with the likely cause and the next check.
3. When the display values were written in later, compare again without asking the devices:

   ```bash
   python3 read_devices.py connection-list.xlsx --compare protocol-test-DATE.json
   ```

4. **Correct the survey only with the user's yes:** `register`, `data_type`, `byte_order`, `scale` and `address`, each with its result file as the source. A hint of the tool needs a second reading at another value first.
5. **Test record:** the sheet "For The Test Record" lists the evidence by the test numbers of `testing-handover`. Copy it to "Measured or seen" if the user wants that. Never fill in the result, a name or a date. The laptop's reading does not show that the panel or the platform reads the same.

## What it can read

| Way | Covers | Needs |
|---|---|---|
| Modbus TCP | Meters and gateways on Ethernet | Nothing more |
| Modbus RTU, ASCII | An RS-485 bus through a USB converter | `pyserial`, and the usual master off the bus |
| RTU over TCP | A converter that passes the bytes through | The usual master off the bus |
| BACnet/IP | Controllers, and MS/TP devices behind a BACnet router | Network number and MAC address for MS/TP |
| MQTT 3.1.1 | Exact topics, for a limited time | The broker's user, if it has one. The password is asked for and not saved |
| OPC UA | Servers that allow reading without login and certificate | `asyncua`. Other servers need the maker's tool |

LoRaWAN, EnOcean and M-Bus are read at their own gateway, or by MQTT when the gateway offers it. BACnet/SC is not covered.

## Rules

- Only devices marked Yes are asked, one question at a time, with a pause. Two unanswered questions end the test of a device.
- Life-safety devices also need the owner's permission on their own line. They are only read.
- A result marked SIMULATED is no evidence for a site.
- Say "the device answered and the value agrees with its display". Never say validated, commissioned or passed: people decide that.
- The files hold network addresses. Keep them inside the project team, and never write a password in them.
- The result is a dated record. It is not a live link, and it does not go into the 3D page.

The tool was tested against simulated devices only. Tell the user so before the first use on a real site, and start with one device that is not critical. Needs Python 3.9 or later and `openpyxl`.
