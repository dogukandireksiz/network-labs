#!/bin/bash

#Clean old namespaces (if they exist)
sudo ip netns del h1 2>/dev/null
sudo ip netns del h2 2>/dev/null

#Create a host
sudo ip netns add h1
sudo ip netns add h2

#Create a cable and set each host
sudo ip link add veth-h1 type veth peer name veth-h2 
sudo ip link set veth-h1 netns h1
sudo ip link set veth-h2 netns h2

#Turn on all interfaces
sudo ip netns exec h1 ip link set lo up
sudo ip netns exec h2 ip link set lo up
sudo ip netns exec h1 ip link set veth-h1 up
sudo ip netns exec h2 ip link set veth-h2 up

#Give IP addresses
sudo ip netns exec h1 ip addr add 10.0.0.1/24 dev veth-h1
sudo ip netns exec h2 ip addr add 10.0.0.2/24 dev veth-h2


#Ping from h1 to h2
sudo ip netns exec h1 ping -c 2 10.0.0.2

#Cleaning
sudo ip netns del h1
sudo ip netns del h2
