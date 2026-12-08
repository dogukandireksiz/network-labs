from mininet.topo import Topo

class MyTopo(Topo):
    "Simple topology example"

    def build(self):
        "Create custom topo"

        #Add hosts and switches
        leftHost = self.addHost('h1')
        rightHost = self.addHost('h2')
        leftSwitch = self.addSwitch('s1')
        rightSwitch = self.addSwitch('s2')

        #Add links
        self.addLink(leftHost,leftSwitch)
        self.addLink(rightHost,rightSwitch)
        self.addLink(leftSwitch,rightSwitch)


class TriangleTopo(Topo):

    def build(self):
        h1 = self.addHost('h1')
        h2 = self.addHost('h2')
        s1 = self.addSwitch('s1')
        s2 = self.addSwitch('s2')
        s3 = self.addSwitch('s3')

        self.addLink(h1,s1)
        self.addLink(h2,s2)
        self.addLink(s1,s2)
        self.addLink(s2,s3)
        self.addLink(s3,s1)


topos = {'mytopo':(lambda: MyTopo()), 'triangle':(lambda: TriangleTopo())}