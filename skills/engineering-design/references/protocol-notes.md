# Protocol notes for the integration specification

Use this to know what to ask for. The maker's document for the exact model always comes first. The limits for buses, cables and addresses that the calculations use are in the io-summary skill, in `references/io-rules.md`.

| Protocol | Ask for | Watch out |
|---|---|---|
| Modbus RTU, ASCII, TCP | Register list with data type, scale and word order. Unit address, speed and parity, or IP address and port | Function code 03 reads holding registers and 04 reads input registers, at most 125 registers in one request. Registers count from 0 in the message, while many lists count from 1. A single register is sent with the high byte first. The order of the two registers of a 32-bit value is the maker's choice, so test it with a known value ([Modbus application protocol V1.1b](https://millenia.cars.aps.anl.gov/software/epics/Modbus_Application_Protocol_V1_1b.pdf)) |
| BACnet/IP, MS/TP | Object list (EDE file or export), device instance, port or MAC address | The device instance runs from 0 to 4,194,302 and is unique on the whole BACnet network. UDP port 47808 is usual, but some sites use others. Devices on different subnets need a broadcast device (BBMD) or foreign device registration ([Chipkin](https://docs.chipkin.com/articles/bacnet-discovery-network-architecture-reference/)) |
| OPC UA | Endpoint, node list with namespace, security policies, a named read-only user | TCP port 4840 is usual. Use Sign and Encrypt, approve certificates by hand, and turn off "accept all certificates" ([FlowFuse](https://flowfuse.com/blog/2026/06/opc-ua-security-best-practices)) |
| MQTT | Broker, topic list, an example message, quality of service, client rights | "At least once" delivery can bring a message twice, so store each reading once by tag and time. The will message tells others that a client was lost ([MQTT 5.0](https://docs.oasis-open.org/mqtt/mqtt/v5.0/mqtt-v5.0.html)) |
| LoRaWAN | Decoder of the payload, sending interval, frequency plan, battery life at that interval | India uses the IN865 plan ([LoRa Alliance RP002](https://lora-alliance.org/wp-content/uploads/2021/05/RP002-1.0.3-FINAL-1.pdf)). The largest message depends on the data rate, so ask the maker if all values fit at the slowest one. Join keys travel apart from the project files |
| M-Bus, EnOcean | Address and data records, or device profile | Both need a converter or gateway that lists the exact device |

## Filling the point fields

- `register`: write it as the maker prints it, such as `40071`, `AI:12`, `ns=2;s=Meter1.kWh` or `site/meter1/energy`. For BACnet, `AI:12` fills object type and number by itself.
- `data_type`: `INT16`, `UINT16`, `INT32`, `UINT32`, `FLOAT32`, `INT64`, `UINT64` or `FLOAT64` also fills the number of registers.
- `scale`: the factor that turns the raw number into the unit of the point.
- A register from a similar model is not evidence. Leave the cell open and add a gap.
