# SDN with Mininet and Ryu

My notes and code for learning Software-Defined Networking (SDN) with **Mininet** and the **Ryu** controller.
The goal is to understand the logic, not to memorize commands.

Reference: [RYU SDN Framework (Ryu Book)](https://book.ryu-sdn.org/en/html/)

## Environment

- Ubuntu
- Mininet
- Open vSwitch (OVS)
- Ryu (in a Python virtual environment: `ryu-env`)
- OpenFlow 1.3

## Files

| File | What it does |
|---|---|
| `example_switch.py` | A learning switch written from the Ryu Book |
| `my_topo.py` | A custom Mininet topology with two switches |
| `simple_monitor.py` | A traffic monitor: flow stats, port stats and per-flow speed (bytes/s) |

---

## 1. Learning Switch (`example_switch.py`)

The switch has no brain. The controller decides where packets go.

**How it works:**

1. When a switch connects, the controller installs a **table-miss rule**
   (`priority=0`, match everything, action = send to controller).
   In OpenFlow 1.3, without this rule the switch drops unknown packets.
2. A packet with no matching rule goes to the controller (**Packet-In**).
3. The controller learns: "this source MAC is on this port" (`mac_to_port`).
4. If the destination MAC is known: install a rule (`priority=1`, match `in_port` + `eth_dst`) with **Flow-Mod**.
   If it is unknown: **FLOOD** and do not install a rule.
5. The controller sends the packet out (**Packet-Out**).

After the rules are installed, the next packets do not go to the controller.

**Run:**

```bash
# Terminal 1
ryu-manager example_switch.py

# Terminal 2
sudo mn -c
sudo mn --controller=remote --switch=ovs,protocols=OpenFlow13
mininet> pingall
mininet> dpctl dump-flows -O OpenFlow13
```

---

## 2. Custom Topology (`my_topo.py`)

```
h1 --- s1 --- s2 --- h2
```

**Run:**

```bash
sudo mn -c
sudo mn --custom my_topo.py --topo mytopo --controller=remote
mininet> net
mininet> pingall
```

There are two switches, so the controller sees two different `dpid` values.
This is why the learning switch keeps a separate MAC table for each switch.

---

## 3. Traffic Monitor (`simple_monitor.py`)

Based on the Ryu Book "Traffic Monitor" chapter. It extends Ryu's built-in `SimpleSwitch13`
(so packets are still forwarded) and adds monitoring.

**How it works:**

- Keeps a list of connected switches (`EventOFPStateChange`).
- A separate thread (`hub.spawn`) asks every switch for stats every 10 seconds
  (`OFPFlowStatsRequest`, `OFPPortStatsRequest`).
- The replies come later as events and are printed as tables.

**My addition: per-flow speed**

The counters (`bytes`, `packets`) are **totals**. They do not show speed.
To get speed, I keep the previous value for each flow and use the difference:

```
bytes/s = (bytes_now - bytes_10s_ago) / 10
```

The key for each flow is `(dpid, in_port, eth_dst)`.

**Run and test:**

```bash
# Terminal 1
ryu-manager simple_monitor.py

# Terminal 2
sudo mn -c
sudo mn --controller=remote --switch=ovs,protocols=OpenFlow13
mininet> pingall
mininet> h1 iperf -s &
mininet> h2 iperf -c 10.0.0.1 -t 30
mininet> h2 pkill iperf
```

**Expected result** (h2 is the client and sends the data, h1 is the server):

| Flow | Meaning | bytes/s |
|---|---|---|
| `in-port 2 -> out-port 1` | h2 -> h1 data | very high |
| `in-port 1 -> out-port 2` | h1 -> h2 TCP ACKs | low |

- Port 2 `rx-bytes` grows (switch receives from h2).
- Port 1 `tx-bytes` grows (switch sends to h1).
- After iperf stops, `bytes/s` goes to 0, but `bytes` stays the same.

---

## What I Learned

- **Control plane vs data plane:** the switch forwards, the controller decides.
- **OpenFlow messages:** HELLO, Features, Packet-In, Flow-Mod, Packet-Out, Stats Request/Reply.
- **A rule = priority + match + actions.**
- **fail_mode:** `standalone` = acts like a normal switch without a controller (`actions=NORMAL`),
  `secure` = drops packets without a controller.
- **OpenFlow version must match.** `dpctl` needs `-O OpenFlow13` when the switch uses 1.3.
- **The controller only sees new traffic.** The first packet is slower; later packets use the installed rules.
- **Match fields are a design choice.** Few fields = fewer rules but less visibility.
  More fields = better stats but more Packet-Ins (risk: control plane saturation under attack).
- **Counters are totals.** Speed comes from the difference between two measurements.
- **Mininet links are virtual.** Speeds like 85 Gbit/s are not real; use `--link=tc,bw=10` for realistic limits.
- **Mininet gives random MAC addresses at every start.**

## Useful Commands

| Command | Purpose |
|---|---|
| `sudo mn -c` | Clean up Mininet |
| `net` | Show the links (which host is on which port) |
| `dpctl dump-flows -O OpenFlow13` | Show the switch flow table |
| `sudo ovs-vsctl show` | Show OVS settings (controller, fail_mode) |
| `hX ip a` / `hX ip link` | Show a host's IP and MAC address |