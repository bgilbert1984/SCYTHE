import unittest

from fusion_engine import RTTAnalyzer


class RouteEpistemicsTests(unittest.TestCase):
    def test_single_trace_timing_flags_are_derived_not_root_causes(self):
        hops = RTTAnalyzer().filter_hops([
            {'hop': 1, 'ip': '203.0.113.1', 'rtt_ms': 3.0},
            {'hop': 2, 'ip': '203.0.113.2', 'rtt_ms': 12.0},
            {'hop': 3, 'ip': '203.0.113.3', 'rtt_ms': 2.0},
        ])
        self.assertEqual(hops[1]['anomaly'], 'rtt_spike')
        self.assertEqual(hops[2]['anomaly'], 'non_monotonic')
        for hop in hops[1:]:
            self.assertEqual(hop['anomaly_evidence_class'], 'DERIVED_INFERENCE')
            self.assertIn('NOT A ROOT-CAUSE CLAIM', hop['anomaly_interpretation'])

    def test_ipv6_localhost_baseline_does_not_blanket_flag_rtt_spike(self):
        # Live IPv6 trace shape: hop 01 is tracepath [LOCALHOST] at 0.01 ms.
        # Using that as the clean baseline flags every later hop as rtt_spike,
        # including hops whose RTT decreased (05: 4.54 → 0.75, 14: 49.62 → 49.55).
        hops = RTTAnalyzer().filter_hops([
            {'hop': 1, 'ip': '[LOCALHOST]', 'rtt_ms': 0.01},
            {'hop': 3, 'ip': '2605:6f01:ffff:ffff:2::13', 'rtt_ms': 1.37},
            {'hop': 4, 'ip': '2605:6f01:ffff:ffff:1::2', 'rtt_ms': 4.54},
            {'hop': 5, 'ip': '2605:6f01:ffff:ffff:1::', 'rtt_ms': 0.75},
            {'hop': 6, 'ip': '2001:550:2:40::32:22', 'rtt_ms': 1.18},
            {'hop': 7, 'ip': '2001:550:0:1000::421c:48e', 'rtt_ms': 1.46},
            {'hop': 8, 'ip': '2001:550:0:1000::9a36:a9b5', 'rtt_ms': 4.00},
            {'hop': 9, 'ip': '2001:550:0:1000::9a36:781', 'rtt_ms': 11.00},
            {'hop': 10, 'ip': '2001:550:0:1000::9a36:ad81', 'rtt_ms': 23.88},
            {'hop': 11, 'ip': '2001:550:0:1000::9a36:ad79', 'rtt_ms': 28.42},
            {'hop': 13, 'ip': '2001:550:0:1000::9a36:a7b9', 'rtt_ms': 49.62},
            {'hop': 14, 'ip': '2001:550:2:4a::10:2', 'rtt_ms': 49.55},
        ])
        by_hop = {hop['hop']: hop for hop in hops}
        self.assertEqual(by_hop[1]['anomaly'], 'loopback')
        self.assertEqual(
            [hop['hop'] for hop in hops if hop.get('anomaly') == 'rtt_spike'],
            [],
        )
        self.assertNotEqual(by_hop[5]['anomaly'], 'rtt_spike')
        self.assertNotEqual(by_hop[14]['anomaly'], 'rtt_spike')
        self.assertIsNone(by_hop[3]['anomaly'])
        self.assertIsNone(by_hop[14]['anomaly'])

        genuine = RTTAnalyzer().filter_hops([
            {'hop': 1, 'ip': '[LOCALHOST]', 'rtt_ms': 0.01},
            {'hop': 2, 'ip': '203.0.113.1', 'rtt_ms': 3.0},
            {'hop': 3, 'ip': '203.0.113.2', 'rtt_ms': 12.0},
        ])
        self.assertEqual(genuine[0]['anomaly'], 'loopback')
        self.assertIsNone(genuine[1]['anomaly'])
        self.assertEqual(genuine[2]['anomaly'], 'rtt_spike')


if __name__ == '__main__':
    unittest.main()
