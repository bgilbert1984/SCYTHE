import subprocess
import threading
import unittest
from types import SimpleNamespace

from fusion_engine import RTTAnalyzer
from rf_scythe_api_server import (_parse_ping_measurement, _parse_tracepath_output,
                                  _parse_traceroute_line, _ping_permission_failure,
                                  _select_tracepath_address, run_pooled_tracepath,
                                  tracepath_runs_from_env)


class NetworkMeasurementParsingTests(unittest.TestCase):
    def test_tracepath_parser_ignores_local_metadata_and_deduplicates_hops(self):
        output = """ 1?: [LOCALHOST] pmtu 1500
 1:  172.28.208.1  0.362ms
 1:  172.28.208.1  0.262ms
 2:  172.16.101.254  7.215ms
 3:  no reply
     Too many hops: pmtu 1500
"""
        self.assertEqual(_parse_tracepath_output(output), [
            {'hop': 1, 'ip': '172.28.208.1', 'rtt_ms': 0.262,
             'rtt_min_ms': 0.262, 'rtt_max_ms': 0.362, 'probe_count': 2},
            {'hop': 2, 'ip': '172.16.101.254', 'rtt_ms': 7.215,
             'rtt_min_ms': 7.215, 'rtt_max_ms': 7.215, 'probe_count': 1},
        ])

    def test_tracepath_parser_ignores_ipv6_localhost_rtt_and_keeps_real_hop(self):
        # IPv6 tracepath reports LOCALHOST with a sub-millisecond RTT. Keeping
        # that line would both hide the real hop-1 reply (lower RTT wins) and
        # feed a near-zero baseline into rtt_spike classification.
        output = """ 1?: [LOCALHOST]                        0.011ms pmtu 1500
 1:  2605:6f01:ffff:ffff:2::13                              1.370ms
 3:  2605:6f01:ffff:ffff:2::13                              1.370ms
 4:  2605:6f01:ffff:ffff:1::2                               4.540ms
 5:  2605:6f01:ffff:ffff:1::                                0.750ms
 6:  2001:550:2:40::32:22                                   1.180ms
"""
        self.assertEqual(
            [(h['hop'], h['ip'], h['rtt_ms']) for h in _parse_tracepath_output(output)],
            [(1, '2605:6f01:ffff:ffff:2::13', 1.37), (3, '2605:6f01:ffff:ffff:2::13', 1.37),
             (4, '2605:6f01:ffff:ffff:1::2', 4.54), (5, '2605:6f01:ffff:ffff:1::', 0.75),
             (6, '2001:550:2:40::32:22', 1.18)])

    def test_parsed_ipv6_trace_does_not_blanket_flag_rtt_spike(self):
        output = """ 1?: [LOCALHOST]                        0.011ms pmtu 1500
 1:  2605:6f01:ffff:ffff:2::13                              1.370ms
 3:  2605:6f01:ffff:ffff:2::13                              1.370ms
 4:  2605:6f01:ffff:ffff:1::2                               4.540ms
 5:  2605:6f01:ffff:ffff:1::                                0.750ms
 6:  2001:550:2:40::32:22                                   1.180ms
 7:  2001:550:0:1000::421c:48e                              1.460ms
 8:  2001:550:0:1000::9a36:a9b5                             4.000ms
 9:  2001:550:0:1000::9a36:781                             11.000ms
10:  2001:550:0:1000::9a36:ad81                            23.880ms
11:  2001:550:0:1000::9a36:ad79                            28.420ms
13:  2001:550:0:1000::9a36:a7b9                            49.620ms
14:  2001:550:2:4a::10:2                                   49.550ms reached
     Resume: pmtu 1500 hops 14 back 12
"""
        hops = RTTAnalyzer().filter_hops(_parse_tracepath_output(output))
        self.assertEqual([hop['ip'] for hop in hops if 'LOCALHOST' in hop['ip']], [])
        self.assertEqual(
            [hop['hop'] for hop in hops if hop.get('anomaly') == 'rtt_spike'],
            [],
        )
        by_hop = {hop['hop']: hop for hop in hops}
        self.assertNotEqual(by_hop[5]['anomaly'], 'rtt_spike')
        self.assertIsNone(by_hop[14]['anomaly'])

    def test_tracepath_spread_is_kept_for_the_reported_address_only(self):
        output = """ 5:  10.0.0.1  4.000ms
 5:  10.0.0.1  9.500ms
 5:  10.0.0.1  4.600ms
 5:  10.0.0.2  3.000ms
 6:  10.0.0.9  1.000ms
"""
        hops = {h['hop']: h for h in _parse_tracepath_output(output)}
        # lowest-RTT reply wins, as before; its spread is its own address's replies
        self.assertEqual(hops[5], {'hop': 5, 'ip': '10.0.0.2', 'rtt_ms': 3.0, 'rtt_min_ms': 3.0,
                                   'rtt_max_ms': 3.0, 'probe_count': 1, 'other_address_probes': 3})
        self.assertNotIn('other_address_probes', hops[6])
        three = _parse_tracepath_output(output.replace('10.0.0.2  3.000', '10.0.0.1  5.200'))[0]
        self.assertEqual((three['ip'], three['rtt_ms'], three['rtt_min_ms'], three['rtt_max_ms'],
                          three['probe_count']), ('10.0.0.1', 4.0, 4.0, 9.5, 4))

    def test_traceroute_line_keeps_first_probe_and_the_run_of_probes_after_it(self):
        line = ' 4  62.115.43.198  12.401 ms  11.900 ms  15.250 ms'
        self.assertEqual(_parse_traceroute_line(line), {
            'hop': 4, 'ip': '62.115.43.198', 'rtt_ms': 12.401,
            'rtt_min_ms': 11.9, 'rtt_max_ms': 15.25, 'probe_count': 3})

    def test_traceroute_line_run_ends_at_a_timeout_or_another_address(self):
        starred = _parse_traceroute_line(' 7  10.1.1.1  2.0 ms * 2.5 ms')
        self.assertEqual((starred['rtt_ms'], starred['rtt_min_ms'], starred['rtt_max_ms'],
                          starred['probe_count']), (2.0, 2.0, 2.0, 1))
        split = _parse_traceroute_line(' 8  10.1.1.1  2.0 ms  2.2 ms 10.1.1.2  9.0 ms')
        self.assertEqual((split['rtt_min_ms'], split['rtt_max_ms'], split['probe_count']), (2.0, 2.2, 2))
        named = _parse_traceroute_line(' 9  core1.example.net (203.0.113.9)  3.1 ms  3.3 ms')
        self.assertEqual((named['ip'], named['probe_count']), ('203.0.113.9', 2))
        self.assertIsNone(_parse_traceroute_line(' 10  * * *'))

    def test_ping_permission_failure_is_not_mislabeled_as_unreachable(self):
        self.assertTrue(_ping_permission_failure(
            'ping: socktype: SOCK_RAW\nping: missing cap_net_raw+p capability or setuid?'))
        self.assertFalse(_ping_permission_failure('5 packets transmitted, 0 received'))

    def test_ping_parser_supports_linux_and_windows_measurements(self):
        linux = _parse_ping_measurement(
            '64 bytes time=11.4 ms\n3 received\nrtt min/avg/max/mdev = 10.1/11.4/12.7/1.3 ms')
        self.assertEqual(linux, {'samples': [11.4], 'received': 3, 'min': 10.1,
                                 'avg': 11.4, 'max': 12.7, 'mdev': 1.3})
        windows = _parse_ping_measurement(
            'Reply from 8.8.8.8: time=69ms\nReply from 8.8.8.8: time<1ms\n'
            'Packets: Sent = 2, Received = 2, Lost = 0\n'
            'Minimum = 0ms, Maximum = 69ms, Average = 34ms')
        self.assertEqual(windows, {'samples': [69.0, 0.5], 'received': 2,
                                   'min': 0.0, 'avg': 34.0, 'max': 69.0, 'mdev': None})


if __name__ == '__main__':
    unittest.main()


class PooledTracepathTests(unittest.TestCase):
    RUN_A = " 1:  10.0.0.1  1.000ms\n 2:  203.0.113.1  10.000ms\n 3:  203.0.113.2  12.000ms\n"
    RUN_B = " 1:  10.0.0.1  1.400ms\n 2:  203.0.113.1  11.500ms\n 3:  203.0.113.9  12.500ms\n"

    @staticmethod
    def runner(outputs, calls=None):
        queue = list(outputs)
        lock = threading.Lock()

        def run(cmd, **kwargs):
            with lock:
                item = queue.pop(0)
                if calls is not None:
                    calls.append((cmd, kwargs))
            if isinstance(item, Exception):
                raise item
            return SimpleNamespace(stdout=item)
        return run

    def test_runs_env_defaults_to_one_and_is_clamped(self):
        for value in (None, '', '  ', 'abc', '0', '-2', '1.5', '1'):
            env = {} if value is None else {'SCYTHE_TRACEROUTE_RUNS': value}
            self.assertEqual(tracepath_runs_from_env(env), 1, value)
        self.assertEqual(tracepath_runs_from_env({'SCYTHE_TRACEROUTE_RUNS': '2'}), 2)
        self.assertEqual(tracepath_runs_from_env({'SCYTHE_TRACEROUTE_RUNS': ' 3 '}), 3)
        self.assertEqual(tracepath_runs_from_env({'SCYTHE_TRACEROUTE_RUNS': '50'}), 3)
        self.assertEqual(tracepath_runs_from_env(None), 1)

    def test_one_run_is_one_direct_call_with_unchanged_arguments(self):
        calls = []
        out, completed = run_pooled_tracepath(['tracepath', '-n', 'x'], 1, runner=self.runner([self.RUN_A], calls))
        self.assertEqual((out, completed), (self.RUN_A, 1))
        self.assertEqual(calls, [(['tracepath', '-n', 'x'],
                                  {'capture_output': True, 'text': True, 'timeout': 60})])

    def test_one_run_failure_propagates_as_before(self):
        err = subprocess.TimeoutExpired('tracepath', 60)
        with self.assertRaises(subprocess.TimeoutExpired):
            run_pooled_tracepath(['t'], 1, runner=self.runner([err]))

    def test_pooled_runs_give_a_spread_for_the_reported_address(self):
        calls = []
        out, completed = run_pooled_tracepath(['t'], 2, runner=self.runner([self.RUN_A, self.RUN_B], calls))
        self.assertEqual((completed, len(calls)), (2, 2))
        hops = {h['hop']: h for h in _parse_tracepath_output(out, runs=2)}
        self.assertEqual((hops[1]['rtt_ms'], hops[1]['rtt_min_ms'], hops[1]['rtt_max_ms'],
                          hops[1]['probe_count']), (1.0, 1.0, 1.4, 2))
        self.assertEqual((hops[2]['rtt_ms'], hops[2]['rtt_max_ms'], hops[2]['probe_count']), (10.0, 11.5, 2))

    def test_a_load_balanced_hop_is_counted_not_mixed_into_the_spread(self):
        out, _ = run_pooled_tracepath(['t'], 2, runner=self.runner([self.RUN_A, self.RUN_B]))
        hop3 = {h['hop']: h for h in _parse_tracepath_output(out, runs=2)}[3]
        self.assertEqual((hop3['ip'], hop3['probe_count'], hop3['other_address_probes']),
                         ('203.0.113.2', 1, 1))
        self.assertEqual((hop3['rtt_min_ms'], hop3['rtt_max_ms']), (12.0, 12.0))

    def test_pooled_majority_count_beats_a_faster_one_probe_address(self):
        # Live calibration shape: two runs reply from the majority branch, one faster
        # reply from another ECMP address must not become the representative hop.
        output = """ 7:  62.115.141.183  12.290ms
 7:  62.115.141.183  12.510ms
 7:  141.136.106.30  8.100ms
"""
        hop = _parse_tracepath_output(output, runs=3)[0]
        self.assertEqual(hop, {'hop': 7, 'ip': '62.115.141.183', 'rtt_ms': 12.29,
                               'rtt_min_ms': 12.29, 'rtt_max_ms': 12.51, 'probe_count': 2,
                               'other_address_probes': 1})
        # Single-run parsing of the same lines still prefers the lowest RTT.
        single = _parse_tracepath_output(output)[0]
        self.assertEqual((single['ip'], single['rtt_ms'], single['probe_count'],
                          single['other_address_probes']),
                         ('141.136.106.30', 8.1, 1, 2))

    def test_two_run_majority_beats_a_faster_one_probe_address(self):
        output = """ 9:  62.115.137.29  14.000ms
 9:  62.115.137.29  14.800ms
 9:  142.250.161.186  6.200ms
"""
        hop = _parse_tracepath_output(output, runs=2)[0]
        self.assertEqual((hop['ip'], hop['rtt_min_ms'], hop['rtt_max_ms'], hop['probe_count'],
                          hop['other_address_probes']),
                         ('62.115.137.29', 14.0, 14.8, 2, 1))

    def test_pooled_equal_count_falls_back_to_lowest_rtt_min(self):
        one_each = """ 4:  203.0.113.1  11.000ms
 4:  203.0.113.2  9.500ms
 4:  203.0.113.3  10.250ms
"""
        hop = _parse_tracepath_output(one_each, runs=3)[0]
        self.assertEqual((hop['ip'], hop['rtt_ms'], hop['rtt_min_ms'], hop['rtt_max_ms'],
                          hop['probe_count'], hop['other_address_probes']),
                         ('203.0.113.2', 9.5, 9.5, 9.5, 1, 2))
        two_each = """ 5:  198.51.100.1  12.000ms
 5:  198.51.100.1  13.400ms
 5:  198.51.100.2  11.100ms
 5:  198.51.100.2  14.800ms
"""
        tied = _parse_tracepath_output(two_each, runs=2)[0]
        self.assertEqual(tied, {'hop': 5, 'ip': '198.51.100.2', 'rtt_ms': 11.1,
                                'rtt_min_ms': 11.1, 'rtt_max_ms': 14.8, 'probe_count': 2,
                                'other_address_probes': 2})

    def test_pooled_majority_does_not_mix_rtts_across_addresses(self):
        output = """ 8:  192.0.2.10  20.000ms
 8:  192.0.2.10  21.500ms
 8:  192.0.2.10  20.750ms
 8:  192.0.2.99  4.000ms
"""
        hop = _parse_tracepath_output(output, runs=3)[0]
        self.assertEqual((hop['ip'], hop['rtt_ms'], hop['rtt_min_ms'], hop['rtt_max_ms'],
                          hop['probe_count'], hop['other_address_probes']),
                         ('192.0.2.10', 20.0, 20.0, 21.5, 3, 1))
        self.assertEqual(
            _select_tracepath_address({'192.0.2.10': [20.0, 21.5, 20.75], '192.0.2.99': [4.0]},
                                      runs=3),
            '192.0.2.10')

    def test_a_failed_run_is_dropped_and_the_others_are_used(self):
        err = subprocess.TimeoutExpired('tracepath', 60)
        out, completed = run_pooled_tracepath(['t'], 3, runner=self.runner([err, self.RUN_A, self.RUN_B]))
        self.assertEqual(completed, 2)
        self.assertEqual({h['hop']: h['probe_count'] for h in _parse_tracepath_output(out, runs=2)}[1], 2)

    def test_every_run_failing_raises_the_first_error(self):
        errs = [OSError('a'), OSError('b')]
        with self.assertRaises(OSError):
            run_pooled_tracepath(['t'], 2, runner=self.runner(errs))

    def test_runs_are_concurrent_not_serial(self):
        barrier = threading.Barrier(3, timeout=5)

        def run(cmd, **kwargs):
            barrier.wait()          # only returns if all three runs are in flight together
            return SimpleNamespace(stdout=PooledTracepathTests.RUN_A)
        out, completed = run_pooled_tracepath(['t'], 3, runner=run)
        self.assertEqual(completed, 3)
