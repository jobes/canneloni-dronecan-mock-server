# 🛰️ Cannelloni DroneCAN Mock Server

A modern, high-fidelity DroneCAN (UAVCAN v0) node simulator written in Python. It communicates via a UDP tunnel using the [Cannelloni](https://github.com/mguentner/cannelloni) protocol, allowing you to emulate real hardware behavior on a virtual CAN bus in Linux.

This simulator is designed for developers of avionics, autopilots, and control systems who need to test DroneCAN interfaces, monitoring tools (like the **DroneCAN GUI Tool**), or develop downstream software without needing physical CAN hardware.

---

## 🌟 Key Features

- **🔄 Bidirectional Communication:** Handles receiving and sending CAN frames encapsulated in Cannelloni UDP packets.
- **💓 DroneCAN Heartbeat:** Periodically broadcasts `uavcan.protocol.NodeStatus` messages with node status (Node Health, Mode, Uptime).
- **🛰️ GPX Flight Simulation (Fix2):** Loads a real flight path from a GPX file (`assets/flight.gpx`) and broadcasts `uavcan.equipment.gnss.Fix2` messages in real time.
- **⛽ ICE Telemetry:** Broadcasts `uavcan.equipment.ice.reciprocating.Status` and `uavcan.equipment.ice.FuelTankStatus` with configurable min/max ranges in `config.yaml`.
- **🎙️ VHF Radio Simulation:** Broadcasts `stork.equipment.vhf_radio.FastStatus` and `stork.equipment.vhf_radio.FullStatus`, and handles `stork.equipment.vhf_radio.Action` service requests.
- **🧪 Stork Engine RPM:** Broadcasts `stork.equipment.ice.EngineRPM` messages.
- **🧬 Dynamic Node Allocation (DNA):** Supports the standard protocol for automatic Node ID assignment (`uavcan.protocol.dynamic_node_id.Allocation`).
- **ℹ️ Node Information:** Responds to `uavcan.protocol.GetNodeInfo` service requests and constructs valid multi-frame responses with node metadata.
- **🛡️ Socket-Free Python implementation:** The Python script communicates strictly via a UDP network socket, meaning it requires no native SocketCAN C-libraries or complex Python wrapper setups to run.

---

## 📐 Architecture Overview

The entire infrastructure consists of three cooperating layers:

1. **Virtual Bus (`vcan0`):** A local Linux SocketCAN interface that client applications and diagnostic tools connect to.
2. **Cannelloni Bridge Daemon:** A C++ daemon that acts as a bridge – passing CAN frames between `vcan0` and a UDP port back and forth.
3. **Mock Server (Python):** This application, which runs on a UDP port and handles/generates DroneCAN protocols internally.

```text
┌────────────────────┐            ┌─────────┐            ┌───────────────┐            ┌────────────────────┐
│  DroneCAN GUI      │ ◄──(CAN)──►│  vcan0  │ ◄──(CAN)──►│  Cannelloni   │ ◄──(UDP)──►│ Python Mock Server │
│  (or autopilot)    │            │ (Linux) │            │ (Bridge Daemon│            │   (Port 20001)     │
└────────────────────┘            └─────────┘            └───────────────┘            └────────────────────┘
```

---

## 📋 Prerequisites

To run the system successfully, you will need:

- **Linux OS** (required for the `vcan` kernel module)
- **Python 3.10+**
- **Cannelloni Daemon** (installed via your package manager or compiled from [source](https://github.com/mguentner/cannelloni))
- Python dependencies (e.g., `pyyaml` and `zeroconf` for mDNS)

---

## 🚀 Quick Start & Setup Guide

### 1. Create a Virtual CAN Interface (`vcan0`)

Load the virtual CAN kernel module and create the `vcan0` interface:

```bash
# Load the virtual CAN module into the Linux kernel
sudo modprobe vcan

# Add a new virtual CAN network interface named vcan0
sudo ip link add dev vcan0 type vcan

# Bring the interface up
sudo ip link set up vcan0
```

### 2. Run the Cannelloni Bridge

Start the `cannelloni` daemon to bridge `vcan0` with UDP ports.

```bash
cannelloni -I vcan0 -R 127.0.0.1 -r 20001 -l 20000
```

_Tip: Keep this command running in a separate terminal window or run it in the background._

### 3. Run the DroneCAN Mock Server

Start the main Python script:

```bash
python3 main.py --config config.yaml --log-level INFO
```

Upon successful startup, a clean dashboard showing the node status will appear in the terminal, and the application will wait for the first incoming packet (the client).

For troubleshooting, you can increase verbosity with `--log-level DEBUG`.

---

## 🛠️ Configuration

You can customize the simulated node's behavior and properties in the `config.yaml` file. The loader merges your values with sensible defaults, so you only need to override the fields you care about.

```yaml
# Cannelloni DroneCAN Mock Node Configuration
node_id: 2
node_name: "gateway.mock"
priority: 4
heartbeat_interval: 1.0
gpx: "assets/flight.gpx"
local_port: 20001
peer_timeout: 10.0
reassembler_session_timeout: 2.0

ice_reciprocating:
  interval: 1.0
  engine_load_percent:
    min: 10
    max: 75
  engine_speed_rpm:
    min: 700
    max: 2400
  throttle_position_percent:
    min: 8
    max: 70

stork_engine_rpm:
  interval: 0.1
  engine_speed_rpm:
    min: 700
    max: 2400

ice_fuel_tank:
  interval: 1.0
  available_fuel_volume_cm3:
    min: 1000.0
    max: 10000.0

vhf_radio:
  radio_instance: 0
  fast_interval: 1.0
  full_interval: 5.0
  active_frequency_khz: 118000
  standby_frequency_khz: 121500
```

To run with a custom configuration file:

```bash
python3 main.py --config path/to/my_config.yaml
```

---

## 📺 Connecting to the DroneCAN GUI Tool

To visualize and interact with our simulated node:

1. Launch the **[DroneCAN GUI Tool](https://dronecan.github.io/GUI_Tool/)**. You can easily run it without global installation using `uv`:
   ```bash
   uv run --python 3.10 --with setuptools --with PyQt5 --with "qtawesome<1.1.0" --with dronecan_gui_tool dronecan_gui_tool
   ```
2. In the **Interface Selection** window:
   - Select **SocketCAN** as the interface type.
   - Choose **`vcan0`** from the interface name dropdown list.
   - You can leave the Bit Rate settings at their default values (the virtual interface ignores them).
3. Click **OK**.
4. **In the GUI, you will immediately see:**
   - The node named `gateway.mock` highlighted green in the node directory list.
   - In the local bus monitor, you will see a constant stream of `uavcan.equipment.gnss.Fix2` messages updating the position in real time based on the GPX path.
   - Double-clicking the node triggers a `GetNodeInfo` service request to verify all metadata response values.

---

## 📁 Project Structure

- `main.py` - Application entry point with CLI flags for config selection and log level.
- `app_runtime.py` - Async runtime, UDP bridge handling, and mDNS advertisement.
- `config_loader.py` - Default config handling, merge logic, and validation.
- `node_factory.py` - Composes the default publishers, services, and reassembler.
- `node.py` - Core logic of the simulated DroneCAN node, binding publishers and service handlers.
- `cannelloni.py` - Encapsulation and decapsulation of CAN frames from and into Cannelloni UDP packets.
- `dronecan.py` - Low-level DroneCAN message serialization and bit packing.
- `reassembler.py` - Reassembles multi-frame transfers from incoming CAN transport frames.
- `publishers/` - Periodic broadcasters for Heartbeat, GNSS, ICE, fuel tank, stork RPM, and VHF radio.
- `services/` - Service handlers for `GetNodeInfo` and VHF radio `Action`.
- `assets/` - Static assets, including flight routes in GPX format.
