#!/bin/bash
# G04 - Linux bridge + router lab
# Run with: sudo ./bridge-router-lab.sh
# The lab stays up after the script ends (for experiments).

# 0) Clean up the old lab (hide errors if nothing exists)            # NEW
for n in h1 h2 h3 r a b; do
  ip netns del $n 2>/dev/null
done
ip link del br0 2>/dev/null

# 1) Part A: bridge br0 + hosts h1, h2, h3 (10.0.0.0/24)
ip link add br0 type bridge
ip link set br0 up

for i in 1 2 3; do
  ip netns add h$i
  ip link add h$i-eth0 type veth peer name br-h$i
  ip link set h$i-eth0 netns h$i
  ip link set br-h$i master br0
  ip link set br-h$i up
  ip netns exec h$i ip addr add 10.0.0.$i/24 dev h$i-eth0
  ip netns exec h$i ip link set h$i-eth0 up                          # NEW (Hata 3)
  ip netns exec h$i ip link set lo up
done

# 2) Part B: router r + hosts a (192.168.1.0/24) and b (192.168.2.0/24)
ip netns add r; ip netns add a; ip netns add b
ip link add a-eth0 type veth peer name r-eth0
ip link add b-eth0 type veth peer name r-eth1
ip link set a-eth0 netns a
ip link set b-eth0 netns b
ip link set r-eth0 netns r
ip link set r-eth1 netns r

ip netns exec r ip addr add 192.168.1.1/24 dev r-eth0
ip netns exec r ip addr add 192.168.2.1/24 dev r-eth1
ip netns exec a ip addr add 192.168.1.10/24 dev a-eth0
ip netns exec b ip addr add 192.168.2.10/24 dev b-eth0

for n in a b r; do ip netns exec $n ip link set lo up; done
ip netns exec r ip link set r-eth0 up
ip netns exec r ip link set r-eth1 up
ip netns exec a ip link set a-eth0 up
ip netns exec b ip link set b-eth0 up

# 3) Routing: default gateways for a and b + IP forwarding on r      # NEW
ip netns exec a ip route add default via 192.168.1.1
ip netns exec b ip route add default via 192.168.2.1
ip netns exec r sysctl -w net.ipv4.ip_forward=1

# 3b) Extra 1: connect the router to br0 (10.0.0.254) and give h1-h3 a gateway
ip link add r-eth2 type veth peer name br-r
ip link set r-eth2 netns r
ip link set br-r master br0
ip link set br-r up
ip netns exec r ip addr add 10.0.0.254/24 dev r-eth2
ip netns exec r ip link set r-eth2 up
for i in 1 2 3; do
  ip netns exec h$i ip route add default via 10.0.0.254
done

# 4) Tests                                                            # NEW
echo "== Test 1: h1 -> h2 (same switch) =="
ip netns exec h1 ping -c 1 10.0.0.2

echo "== Test 2: h1 -> h3 (same switch) =="
ip netns exec h1 ping -c 1 10.0.0.3

echo "== Test 3: a -> b (through the router, expect ttl=63) =="
ip netns exec a ping -c 1 192.168.2.10

echo "== Test 4: h1 -> b (switch + router, expect ttl=63) =="
ip netns exec h1 ping -c 1 192.168.2.10
