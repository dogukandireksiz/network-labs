from operator import attrgetter
from ryu.app import simple_switch_13
from ryu.controller import ofp_event
from ryu.controller.handler import MAIN_DISPATCHER, DEAD_DISPATCHER
from ryu.controller.handler import set_ev_cls
from ryu.lib import hub


class SimpleMonitor13(simple_switch_13.SimpleSwitch13):

    def __init__(self,*args, **kwargs):
        super(SimpleMonitor13, self).__init__(*args, **kwargs)
        self.datapaths = {}
        self.monitor_thread = hub.spawn(self._monitor)
        self.prev_bytes = {}

    @set_ev_cls(ofp_event.EventOFPStateChange,[MAIN_DISPATCHER,DEAD_DISPATCHER])
    def _state_change_handler(self,ev):
        datapath = ev.datapath
        if ev.state == MAIN_DISPATCHER:
            if datapath.id not in self.datapaths:
                self.logger.debug('register datapath: %016x',datapath.id)
                self.datapaths[datapath.id] = datapath
        elif ev.state == DEAD_DISPATCHER:
            if datapath.id in self.datapaths:
                self.logger.debug('unregister datapath: %016x',datapath.id)
                del self.datapaths[datapath.id]

    def _monitor(self):
        while True:
            for dp in self.datapaths.values():
                self._request_stats(dp)
            hub.sleep(10)


    def _request_stats(self, datapath):
        self.logger.debug('send stats request: %016x',datapath.id)
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser

        req = parser.OFPFlowStatsRequest(datapath)
        datapath.send_msg(req)

        req = parser.OFPPortStatsRequest(datapath, 0, ofproto.OFPP_ANY)
        datapath.send_msg(req)

    @set_ev_cls(ofp_event.EventOFPFlowStatsReply, MAIN_DISPATCHER)
    def _flow_stats_reply_handler(self, ev):
        body = ev.msg.body
        dpid = ev.msg.datapath.id

        header = (f"{'datapath':<16} {'in-port':>7} {'eth-dst':>17} "
                  f"{'out-port':>8} {'packets':>8} {'bytes':>12} {'bytes/s':>12}")
        self.logger.info('')
        self.logger.info(header)
        self.logger.info('-' * len(header))

        for stat in sorted([flow for flow in body if flow.priority == 1],
                           key=lambda flow: (flow.match['in_port'],
                                             flow.match['eth_dst'])):
            velocity = 0   # her flow icin sifirdan basla (dongunun icinde!)

            key = (dpid, stat.match['in_port'], stat.match['eth_dst'])
            value = stat.byte_count

            if key in self.prev_bytes:
                difference = value - self.prev_bytes[key]
                velocity = difference / 10

            self.prev_bytes[key] = value

            self.logger.info(f"{dpid:016x} {stat.match['in_port']:>7x} "
                             f"{stat.match['eth_dst']:>17} "
                             f"{stat.instructions[0].actions[0].port:>8x} "
                             f"{stat.packet_count:>8d} {stat.byte_count:>12d} "
                             f"{velocity:>12.0f}")

    @set_ev_cls(ofp_event.EventOFPPortStatsReply, MAIN_DISPATCHER)
    def _port_stats_reply_handler(self, ev):
        body = ev.msg.body
        dpid = ev.msg.datapath.id

        header = (f"{'datapath':<16} {'port':>8} {'rx-pkts':>8} {'rx-bytes':>12} "
                  f"{'rx-err':>6} {'tx-pkts':>8} {'tx-bytes':>12} {'tx-err':>6}")
        self.logger.info('')
        self.logger.info(header)
        self.logger.info('-' * len(header))

        for stat in sorted(body, key=attrgetter('port_no')):
            self.logger.info(f"{dpid:016x} {stat.port_no:>8x} "
                             f"{stat.rx_packets:>8d} {stat.rx_bytes:>12d} "
                             f"{stat.rx_errors:>6d} {stat.tx_packets:>8d} "
                             f"{stat.tx_bytes:>12d} {stat.tx_errors:>6d}")