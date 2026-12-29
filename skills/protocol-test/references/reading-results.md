# Reading the results

| State | Likely cause | Next check |
|---|---|---|
| Agrees | Map and device fit at this value | Repeat at a clearly different value before the map is taken as right |
| Read | A value came back, and nobody compared it | Read the display at the same moment and use `--compare` |
| Differs | Wrong word order, data type, scale, CT or VT ratio, or a neighbouring register | The hint in "Why", then the maker's list |
| Outside the range | As above, or a real fault | Compare with the display |
| Order open | The map lacks the word order | Choose the value that fits the display, then confirm with a second value |
| Refused: no such register | Register list counts from 1 instead of 0, wrong function code, wrong model or firmware | "List starts at", then the list for this exact model |
| Refused: function not supported | Holding and input registers mixed up | Function code 3 or 4 |
| No answer, all devices on a bus | Speed, parity, A and B swapped, missing end resistor, second master | Settings first, then the wiring by a qualified person |
| No answer, one device | Wrong address, no supply, or the address is used twice | Address on the device itself |
| No answer through a Modbus gateway | Exception 10 or 11 comes from the gateway: the device behind it is silent | The unit address and the bus behind the gateway |
| Not tested | No permission, or an open entry in the list | The reason in "Why" |

## Notes on the protocols

- **Modbus:** registers count from 0 in the message, while many lists count from 1. A 16-bit register travels with the high byte first, but the order of the two registers of a 32-bit value is the maker's choice ([Modbus application protocol V1.1b](https://cars.uchicago.edu/software/epics/Modbus_Application_Protocol_V1_1b.pdf)). Port 502 is registered for Modbus TCP, and a device directly on Ethernet normally takes unit 255 ([Messaging on TCP/IP guide V1.0b](https://millenia.cars.aps.anl.gov/software/epics/Modbus_Messaging_Implementation_Guide_V1_0b.pdf)).
- **40001 notation:** 40071 is holding register 71 and is sent as address 70. Some makers print 40071 and mean the number itself. Then fill "List starts at" and the function code. The result shows the address that was sent.
- **BACnet:** the tool also reads the unit and the status flags of an analog object. "Overridden" or "out of service" means that the value may not come from the sensor. It asks one address directly, so it finds no other devices.
- **MQTT:** a stored (retained) message can be old. Wait for a fresh one before you compare it.
- **OPC UA:** the status and the time come from the server.

The hint in "Why" tries other data types, word orders and powers of ten on the bytes that were already read. Several settings can fit one number by chance, above all with 16-bit values.
