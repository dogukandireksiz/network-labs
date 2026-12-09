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
| `custom_topo.py` | Custom Mininet topologies: `mytopo` (two switches) and `triangle` (three switches in a loop) |
| `simple_monitor.py` | A traffic monitor: flow stats, port stats and per-flow speed (bytes/s) |
| `simple_switch_stp_13.py` | A learning switch with Spanning Tree Protocol (Ryu `stplib`) |
| `netns-lab.sh` | Builds two hosts and a cable by hand with Linux network namespaces + veth |
| `flow_removed_switch.py` | Learning switch with `idle_timeout` that logs every removed flow (FlowRemoved) |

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

## 2. Custom Topology (`custom_topo.py`)

```
h1 --- s1 --- s2 --- h2
```

**Run:**

```bash
sudo mn -c
sudo mn --custom custom_topo.py --topo mytopo --controller=remote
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

## 4. Spanning Tree Protocol (`simple_switch_stp_13.py`)

Topology `triangle` in `custom_topo.py`:

```
 h1 - s1 ------ s2 - h2
        \      /
          s3          (s3 has no host)
```

**The problem:** the three switches form a **loop**. A broadcast packet (for example ARP) goes around forever
and is copied at every switch: a **broadcast storm**. I saw it with a normal learning switch
(the same MAC address appeared on different ports again and again: MAC flapping).

**The solution:** STP elects a **root bridge** and **blocks** one port so the loop is broken.
A port moves through `BLOCK -> LISTEN -> LEARN -> FORWARD` (LISTEN and LEARN take 15 s each = forward delay).

The app uses Ryu's `stplib` with fixed bridge priorities (`s1=0x8000`, `s2=0x9000`, `s3=0xa000`),
so **s1 is the root**. On a topology change it deletes the learned flows and the MAC table.

**Run:**

```bash
# Terminal 1
ryu-manager simple_switch_stp_13.py 2>&1 | grep STP

# Terminal 2
sudo mn -c
sudo mn --custom custom_topo.py --topo triangle --controller=remote --switch=ovs,protocols=OpenFlow13
```

**Result:** s1 = root bridge, **s3 port 1 = NON_DESIGNATED / BLOCK**. Traffic h1 -> h2 goes s1 -> s2 directly.

### Failover test

Measure the outage with a background ping (one ping per second, with timestamps):

```bash
mininet> h1 ping -D h2 > /tmp/stp_ping.txt &
mininet> sh ovs-vsctl del-port s1 s1-eth2      # pull out the s1-s2 cable
mininet> sh ovs-vsctl del-port s2 s2-eth2
mininet> h1 pkill ping
mininet> sh cat /tmp/stp_ping.txt              # look for the gap in icmp_seq
```

**Finding: `link s1 s2 down` does not work with `stplib`.** The link came back up by itself.
The reason is in `ryu/lib/stplib.py`: the OpenFlow 1.3 `OFPPortMod` uses `mask = 0b1100101`.
Bit 0 of the mask is `OFPPC_PORT_DOWN`, and the config for every STP state writes it as 0 (= port up).
So when Mininet sets the port down, stplib sends a Port-Mod (to set `DISABLE`) that also turns the port back up.
Deleting the port with `ovs-vsctl del-port` is a realistic failure: a deleted port cannot be turned back on.

**Measured outages:**

| Test | What happened | Outage |
|---|---|---|
| `link s1 s2 down` | The link came back up; STP re-opened the **same** link | ~30 s |
| `del-port`, only the s1 side at first | s2 did not see the failure and waited for BPDUs to time out (`Wait BPDU timer is exceeded`), then traffic moved to **s1 -> s3 -> s2** (s3 port 1: BLOCK -> FORWARD) | ~65 s |

STP is slow: ~30 s when both sides see the failure, much longer when only one side does.
These numbers are my baseline for faster methods later (controller-based path recalculation, fast failover groups).

---

## 5. Network Namespaces by Hand (`netns-lab.sh`)

Mininet does not use virtual machines. It uses Linux features:

| In Mininet | In Linux |
|---|---|
| A host (`h1`) | A **network namespace**: a separate, empty network world |
| A cable | A **veth pair**: a virtual cable with two ends |
| `h1 <command>` | `ip netns exec h1 <command>` |

The script builds two hosts and one cable, gives them `10.0.0.1/24` and `10.0.0.2/24`, pings h1 -> h2 and cleans up.

- A new namespace has only `lo`, and it is **DOWN**. Every interface must be set **UP**.
- The script deletes old namespaces **at the start** too (`2>/dev/null` hides the "not found" error),
  so it works again even if a previous run crashed (idempotent).

```bash
chmod +x netns-lab.sh
./netns-lab.sh
```

---

## 6. OpenFlow in Wireshark

Ryu listens on `127.0.0.1:6653` (TCP), so capture on the **loopback (`lo`)** interface with the filter `openflow_v4`.
Start the capture **before** Mininet, because the handshake happens only once.

| Order | Message | Meaning |
|---|---|---|
| 1 | HELLO | Version agreement (OpenFlow 1.3) |
| 2 | FEATURES_REQUEST / REPLY | "Who are you?" -> datapath ID |
| 3 | MULTIPART PORT_DESC | The controller asks for the port list |
| 4 | FLOW_MOD | The table-miss rule |
| - | ECHO_REQUEST / REPLY | Keepalive, about every 5 s |

Useful filters: `openflow_v4.type == 10` (PACKET_IN), `openflow_v4.type == 14` (FLOW_MOD).

What I saw:

- **PACKET_INs before any ping:** hosts send IPv6 packets by themselves when an interface comes up.
  They go to multicast MACs (`33:33:...`), which are never learned, so they are always flooded and never get a rule.
- **One ping = 3 PACKET_INs:** ARP request (flood, no rule) -> ARP reply (rule to h1) -> first echo request (rule to h2).
  The echo reply already matches a rule, so it never reaches the controller.
- The ping itself is not visible on `lo`: it is data-plane traffic on the veth cables. On `lo` only its effects appear.

---

## 7. Manual Flows, Timeouts and FlowRemoved (`flow_removed_switch.py`)

### Without a controller

```bash
sudo mn --controller=none --switch=ovs,protocols=OpenFlow13
mininet> sh ovs-ofctl -O OpenFlow13 add-flow s1 "idle_timeout=30,in_port=1,actions=output:2"
mininet> sh ovs-ofctl -O OpenFlow13 add-flow s1 "idle_timeout=30,in_port=2,actions=output:1"
mininet> h1 ping -c 2 h2
mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s1
```

- With no rules, `fail_mode=secure` drops everything. Rules are needed in **both** directions.
- `actions=` must be the **last** part of the rule.
- Port-based rules only work for two hosts. With more hosts you must match the destination MAC.

### idle_timeout vs hard_timeout

| | idle_timeout | hard_timeout |
|---|---|---|
| Counts from | the last packet | the rule's creation |
| A new packet | resets the timer | changes nothing |
| Test: 30 s ping | idle=10: 30/30 received | hard=15: cut after ~15 s |
| Used for | cleaning unused rules | forcing the controller to decide again |

### FlowRemoved

The learning switch now adds `idle_timeout=10` and the flag `OFPFF_SEND_FLOW_REM` to the learned rules
(not to the table-miss rule, which must never expire). When a rule is removed, the switch sends a
**FLOW_REMOVED** message with the reason, duration, packet count and byte count.

```bash
ryu-manager flow_removed_switch.py
```

Example after `h1 ping -c 3 h2`:

```
Flow removed: reason=IDLE_TIMEOUT eth_dst=<h1> duration=15 packet_count=4 byte_count=336
Flow removed: reason=IDLE_TIMEOUT eth_dst=<h2> duration=15 packet_count=3 byte_count=238
```

- 336 = 3 echo replies (98 B) + 1 ARP (42 B). 238 = 2 echo requests + 1 ARP:
  the first echo request went through the controller (Packet-Out), so the rule did not count it.
- `duration=15`, not ~12: a late ARP packet reset the idle timer.
- Each line is a finished **flow record**, the same kind of data many intrusion-detection datasets use.

---

## 8. Bandwidth Limit Test

```bash
sudo mn --controller=remote --switch=ovs,protocols=OpenFlow13 --link=tc,bw=10
```

`tc` (Linux traffic control) limits each link to 10 Mbit/s. This is done by the Linux kernel, not by OpenFlow.

| Measurement | Result |
|---|---|
| iperf (h2 -> h1) | 9.59 Mbit/s (headers and TCP slow start make it a bit lower than 10) |
| My traffic monitor | 1,200,158 bytes/s x 8 = 9.6 Mbit/s |

The monitor showed 993k, 1.2M and 365k bytes/s for steady traffic. A speed is always an **average over a window**:
the first and last 10-second windows were only partly filled by the 20-second iperf test.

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
- **A Mininet host is a network namespace, and a link is a veth pair.**
- **The network is never silent:** IPv6 and ARP packets appear without any user traffic.
- **The controller is asked only the first time;** after the rule is installed, the switch works alone.
- **Timeouts:** idle = remove when unused, hard = remove after a fixed time. The table-miss rule must never expire.
- **Port stats are from the switch's view:** `rx` = into the switch, `tx` = out of the switch.
- **STP prevents loops but is slow** (~30 s or more to recover). Library details matter: `stplib` turns ports back up.

## Useful Commands

| Command | Purpose |
|---|---|
| `sudo mn -c` | Clean up Mininet |
| `net` | Show the links (which host is on which port) |
| `dpctl dump-flows -O OpenFlow13` | Show the switch flow table |
| `sudo ovs-vsctl show` | Show OVS settings (controller, fail_mode) |
| `hX ip a` / `hX ip link` | Show a host's IP and MAC address |
| `links` | Show link status |
| `sh ovs-ofctl -O OpenFlow13 add-flow s1 "<match>,actions=<action>"` | Write a rule by hand |
| `sh ovs-vsctl get-fail-mode s1` | Show the fail mode |
| `sh ovs-vsctl del-port s1 s1-eth2` | Remove a port (simulate a pulled cable) |
| `h1 iperf -s &` then `h2 iperf -c 10.0.0.1 -t 20` | Throughput test (server first!) |