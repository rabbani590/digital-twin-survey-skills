---
name: system-architecture
description: Draw the system, network and communication architecture of a building automation, BMS, IoT or digital twin project from a site survey - field devices, protocol converters, controllers, gateways, network, edge, cloud and dashboards - with existing, proposed, optional and unconfirmed items marked. Use when someone asks for a system architecture, network diagram, communication architecture, block diagram, riser of the control system or topology for a hospital, hotel, plant, office or campus.
---

# System architecture

Turns `survey.json` into drawings that an engineer can check and a client can read. The same drawings go into the solution document by themselves, so they cannot disagree with it.

## Steps

1. **Get `survey.json`.** Use the existing file, or convert the notes with [references/survey-format.md](references/survey-format.md). If the IO summary skill wrote a file with points, use that one: the links then show the signal types.
2. **Record the network that is known.** Fill these only from the survey, the client or an agreed design:
   - `panel`, `protocol` and `reads` on devices
   - `connects_to`, `protocol` and `network_zone` on panels
   - `network_nodes`: switches, routers, firewalls, edge computers, servers, cloud services and dashboards, with `links` in the direction of the dashboards
3. **Draw.**

   ```bash
   python3 <skill folder>/scripts/draw_architecture.py survey.json architecture.html --images drawings
   ```

   The page works offline and prints. `--images` also writes each drawing as PNG, for Word or slides, and as SVG, which stays sharp and can be edited.
4. **Look at every drawing.** Read the `CHECK` lines, correct `survey.json` and draw again. Never correct a picture by hand.
5. **Report** what is still to be confirmed, most important first: the platform and hosting, the network connection, then missing protocols.

## What it draws

| Drawing | Shows |
|---|---|
| System architecture | All layers on one page: equipment, field devices, protocol converters, controllers and gateways, network, edge, platform, applications |
| Network and platform | The way from each panel to the users, with every recorded switch, router, server and cloud service |
| Field devices | Each kind of device with its tags and link, and the converter and panel that read it. Long lists run over several pages |

The page also has a connection table, the load on each panel, the points to confirm, and what was left out and why.

## How items are marked

| Mark | Meaning |
|---|---|
| Existing | `status: existing` |
| Proposed | `status: new` |
| Replacement | A new device with `replaces`. The old one is not drawn |
| Optional, Conditional | `scope` in the survey. Dashed |
| To confirm | The status is unknown, or the survey only implies the item. Dashed |

Only these are drawn without being in the survey, always as "To confirm": the panel for a device that has none, a LoRaWAN or EnOcean gateway or an M-Bus converter when such devices exist and none is listed, a protocol converter when a panel does not list a protocol in use, the site network, the platform and the dashboards.

## Rules

- Never add a cloud service, protocol, switch or address that nobody has named. "To confirm" is a correct answer.
- Equipment that the client does not want connected (`monitor: false`) is not drawn.
- Life-safety equipment is only read. Commands on it are not drawn, and the script names them.
- An arrow in both directions means that the points include commands (AO or DO). It is not a permission: the client approves each command.
- The drawings show how data flows. They are not wiring diagrams, and the load on a panel is what it must carry, not proof that it can. Compare it with the datasheet. Loads, gateways and converters come from the same calculation as the IO summary and BOM.
- Leave network addresses and passwords out of `spec` and `notes`.

Needs Python 3.9 or later and `pillow`.
