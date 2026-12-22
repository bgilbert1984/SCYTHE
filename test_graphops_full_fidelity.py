import io
import json
import time
import unittest
from unittest.mock import MagicMock, patch
from urllib import error

import os
import tempfile

from graphops_full_fidelity import (OllamaCloudReportError, OllamaCloudTimeoutError,
                                    OllamaCloudTruncatedReportError, _cloud_reasoning_effort,
                                    _fold_confusable_text, _parse_cloud_report, ask_mistral, ask_ollama_cloud,
                                    load_mistral_api_key,
                                    build_full_fidelity_capsule, disclosure_receipt,
                                    evaluate_evidence_compatibility, validate_cloud_report)
from scythe_orchestrator import (_HOST_TRACE_EVIDENCE, app)


def evidence_fixture():
    trace = {
        'evidenceId': 'trace-test', 'target': '20.189.172.33', 'capturedAt': 1770000000.125,
        'selection': {'entityId': 'host:20.189.172.33', 'graphRevision': 'graph-exact'},
        'probe': {'status': 'ok', 'rtt_avg_ms': 26.0, 'authorization': 'must-not-leave'},
        'traceroute': {'status': 'ok', 'tool_used': 'nmap', 'hops': [
            {'hop': 1, 'ip': '172.28.208.1', 'rtt_ms': 1.01,
             'anomaly': 'private_backbone', 'packet_payload': 'must-not-leave'},
            {'hop': 2, 'ip': '104.44.22.146', 'rtt_ms': 34.17,
             'geo': {'city': 'Redmond', 'lat': 47.674, 'lon': -122.121}},
        ]},
        'evidenceClasses': {'target': 'OBSERVED', 'rtt': 'MEASURED',
                            'route': 'MEASURED', 'geography': 'INFERRED'},
        'measurementSummary': {'rttMeasured': True, 'routeMeasured': True},
        'boundary': 'GEOIP IS INFERRED', 'rawPacketsExposed': False,
    }
    resolved = {
        'graphRevision': 'graph-exact',
        'node': {'id': 'host:20.189.172.33', 'kind': 'network_host',
                 'labels': {'ip': '20.189.172.33', 'asn': 8075, 'org': 'Microsoft',
                            'note': 'Bearer must-not-leave'},
                 'metadata': {'api_key': 'must-not-leave', 'raw': 'engine internal'}},
        'incidentEdges': [{'id': 'edge:1', 'kind': 'network_flow',
                           'source': 'host:local', 'target': 'host:20.189.172.33',
                           'labels': {'last_seen': '2026-08-12T06:49:00.097Z',
                                      'cookie': 'must-not-leave'}}],
        'memberNodes': [],
    }
    return trace, resolved


class FullFidelityCapsuleTests(unittest.TestCase):
    def setUp(self):
        _HOST_TRACE_EVIDENCE.clear()

    def test_capsule_preserves_exact_facts_and_evidence_classes_but_not_secrets(self):
        trace, resolved = evidence_fixture()
        capsule = build_full_fidelity_capsule(
            'Explain this path', {'kind': 'graph-node', 'entityId': 'host:20.189.172.33',
                                  'graphRevision': 'graph-exact'}, resolved, trace)
        encoded = json.dumps(capsule, sort_keys=True)
        self.assertIn('20.189.172.33', encoded)
        self.assertIn('104.44.22.146', encoded)
        self.assertIn('47.674', encoded)
        self.assertIn('2026-08-12T06:49:00.097Z', encoded)
        self.assertIn('MEASURED', encoded)
        self.assertIn('INFERRED', encoded)
        self.assertNotIn('must-not-leave', encoded)
        self.assertNotIn('engine internal', encoded)
        self.assertEqual(len(capsule['sha256']), 64)
        receipt = disclosure_receipt(capsule, 'gpt-oss:20b')
        self.assertEqual(receipt['disclosed']['exactIpAddresses'], 3)
        self.assertEqual(receipt['disclosed']['exactLocations'], 1)
        self.assertFalse(receipt['directiveExecution'])

    def test_cloud_guardrails_remove_geoip_itineraries_and_single_trace_causes(self):
        trace, resolved = evidence_fixture()
        trace['traceroute']['hops'][1]['physics_anomaly'] = {
            'type': 'relay_chain', 'evidence_class': 'DERIVED_INFERENCE'}
        capsule = build_full_fidelity_capsule(
            'Explain', {'kind': 'graph-node', 'entityId': 'host:20.189.172.33',
                        'graphRevision': 'graph-exact'}, resolved, trace)
        report = validate_cloud_report({
            'situation': 'The path likely traverses Seattle and Virginia before it returns.',
            'anomalies': 'One non-monotonic response',
            'measuredVsInferred': 'RTT measured and GeoIP inferred',
            'assessment': 'The RTT spike suggests transient congestion and a routing change.',
            'falsifier': 'Repeat the trace', 'direction': 'analysis', 'confidence': .88,
        }, capsule)
        self.assertIn('UNSUPPORTED PHYSICAL-ROUTE CLAIM REMOVED', report['situation'])
        self.assertIn('UNCORROBORATED TIMING-CAUSE CLAIM REMOVED', report['assessment'])
        self.assertIn('Run repeated fixed-flow traceroutes', report['direction'])
        self.assertEqual(report['confidence'], .25)
        self.assertIn('NON_ACTIONABLE_DIRECTION_REPLACED', report['validationConstraints'])
        self.assertIn('DIFFERENTIAL_RTT_ANOMALY_CONFIDENCE_CEILING_0.50',
                      report['validationConstraints'])

    def test_question_evidence_compatibility_refuses_missing_temporal_and_sample_claims(self):
        trace, resolved = evidence_fixture()
        question = ('Identify conclusions using stale evidence; expose every inference made from absence; '
                    'test whether quantization or interpolation explains this anomaly')
        capsule = build_full_fidelity_capsule(question, {
            'kind': 'graph-node', 'entityId': 'host:20.189.172.33',
            'graphRevision': 'graph-exact'}, resolved, trace)
        self.assertFalse(capsule['evidenceCompatibility']['compatible'])
        classes = {item['class'] for item in capsule['evidenceCompatibility']['missing']}
        self.assertEqual(classes, {'TEMPORAL_FRESHNESS', 'SENSOR_NEGATIVE_EVIDENCE',
                                   'QUANTIZATION_PROVENANCE', 'INTERPOLATION_PROVENANCE'})
        report = validate_cloud_report({
            'situation': 'A claim', 'anomalies': 'An anomaly', 'measuredVsInferred': 'Mixed',
            'assessment': 'Certain', 'falsifier': 'Repeat', 'direction': 'Measure', 'confidence': .9,
        }, capsule)
        self.assertIn('QUESTION-EVIDENCE MISMATCH', report['situation'])
        self.assertIn('INSUFFICIENT COMPATIBLE EVIDENCE', report['assessment'])
        self.assertEqual(report['confidence'], .1)

    def test_infrastructure_evidence_is_disclosed_with_explicit_classes(self):
        trace, resolved = evidence_fixture()
        infrastructure = {'schemaVersion': 'graphops.infrastructure.v1', 'domains': [{'id': 'asn:8075'}],
                          'observedFlows': [{'id': 'flow:1', 'evidenceClass': 'OBSERVED'}],
                          'modeledPathCandidates': [{'id': 'path:1', 'evidenceClass': 'MODELED_CANDIDATE'}]}
        capsule = build_full_fidelity_capsule('Explain infrastructure', {
            'kind': 'graph-node', 'entityId': 'host:20.189.172.33',
            'graphRevision': 'graph-exact'}, resolved, trace, infrastructure)
        self.assertTrue(capsule['evidenceCompatibility']['compatible'])
        receipt = disclosure_receipt(capsule, 'gpt-oss:20b')
        self.assertEqual(receipt['disclosed']['infrastructureDomains'], 1)
        self.assertEqual(receipt['disclosed']['observedInfrastructureFlows'], 1)

    def test_cloud_infrastructure_is_selection_focused_exact_and_hash_bound(self):
        trace, resolved = evidence_fixture()
        paths = [{'id': f'ris-{index}', 'prefix': f'20.{index}.0.0/16', 'originAsn': 8075,
                  'collectorId': 'rrc20', 'evidenceClass': 'CONTROL_PLANE_OBSERVATION'}
                 for index in range(40)]
        infrastructure = {'schemaVersion': 'graphops.infrastructure.v1', 'graphRevision': 'graph-exact',
            'domains': [
                {'id': 'asn:8075', 'asn': 8075, 'observedHostIds': ['host:20.189.172.33'],
                 'prefixes': ['20.0.0.0/8']},
                {'id': 'asn:54113', 'asn': 54113, 'observedHostIds': ['host:151.101.1.91'],
                 'prefixes': ['151.101.0.0/16']}],
            'observedFlows': [{'id': 'flow-1', 'sourceDomain': 'asn:8075', 'targetDomain': 'asn:54113'}],
            'peeringdbEvidence': {'datasetRevision': 'pdb-1', 'networks': [
                {'asn': 8075}, {'asn': 54113}]},
            'controlPlaneEvidence': {'snapshotRevision': 'ris-1', 'controlPlanePaths': paths},
            'infrastructureContradictions': {'schemaVersion': 'graphops.infrastructure-contradictions.v1',
                                              'findings': [], 'changes': [], 'withheld': []}}
        capsule = build_full_fidelity_capsule('Explain infrastructure', {
            'kind': 'graph-node', 'entityId': 'host:20.189.172.33',
            'graphRevision': 'graph-exact'}, resolved, trace, infrastructure)
        frame = capsule['infrastructureEvidence']; projection = frame['capsuleProjection']
        self.assertEqual(projection['mode'], 'SELECTION_FOCUSED_EXACT_RECORDS')
        self.assertEqual(len(frame['controlPlaneEvidence']['controlPlanePaths']), 32)
        self.assertEqual(projection['omittedCounts']['controlPlanePaths'], 8)
        self.assertEqual(len(projection['sourceSnapshotSha256']), 64)
        self.assertEqual(frame['controlPlaneEvidence']['controlPlanePaths'][-1]['id'], 'ris-39')
        receipt = disclosure_receipt(capsule, 'gpt-oss:20b')
        self.assertEqual(receipt['capsuleProjection']['omittedCounts']['controlPlanePaths'], 8)

    def test_control_plane_and_declared_questions_require_their_exact_layers(self):
        trace, resolved = evidence_fixture()
        infrastructure = {'schemaVersion': 'graphops.infrastructure.v1', 'domains': [
                          {'id': 'asn:8075', 'asn': 8075, 'prefixes': ['20.0.0.0/8'],
                           'observedHostIds': ['host:20.189.172.33']}], 'observedFlows': [],
                          'peeringdbEvidence': {'networks': [{'asn': 8075}]},
                          'controlPlaneEvidence': {'controlPlanePaths': [{
                              'prefix': '20.0.0.0/8', 'collectorId': 'rrc20',
                              'originAsn': 8075,
                              'evidenceClass': 'CONTROL_PLANE_OBSERVATION'}]}}
        capsule = build_full_fidelity_capsule('Compare BGP RIS evidence with PeeringDB facility presence', {
            'kind': 'graph-node', 'entityId': 'host:20.189.172.33',
            'graphRevision': 'graph-exact'}, resolved, trace, infrastructure)
        self.assertTrue(capsule['evidenceCompatibility']['compatible'])
        self.assertIn('CONTROL_PLANE', capsule['evidenceCompatibility']['available'])
        self.assertIn('PEERINGDB_DECLARED', capsule['evidenceCompatibility']['available'])

    def test_contradiction_evidence_is_disclosed_without_promoting_a_verdict(self):
        trace, resolved = evidence_fixture()
        infrastructure = {'schemaVersion': 'graphops.infrastructure.v1', 'domains': [],
                          'observedFlows': [], 'infrastructureContradictions': {
                              'schemaVersion': 'graphops.infrastructure-contradictions.v1',
                              'findings': [{'kind': 'ORIGIN_DISAGREEMENT', 'status': 'UNRESOLVED',
                                            'boundary': 'NOT A HIJACK DETERMINATION'}],
                              'changes': [{'kind': 'ORIGIN_CHANGE_OBSERVED'}],
                              'withheld': [{'kind': 'ABSENCE_INFERENCE_WITHHELD'}]}}
        capsule = build_full_fidelity_capsule('Explain this source disagreement', {
            'kind': 'graph-node', 'entityId': 'host:20.189.172.33',
            'graphRevision': 'graph-exact'}, resolved, trace, infrastructure)
        self.assertTrue(capsule['evidenceCompatibility']['compatible'])
        full_receipt = disclosure_receipt(capsule, 'gpt-oss:20b')
        receipt = full_receipt['disclosed']
        self.assertEqual(receipt['infrastructureContradictions'], 1)
        self.assertEqual(receipt['controlPlaneChanges'], 0)
        self.assertEqual(full_receipt['capsuleProjection']['omittedCounts']['controlPlaneChanges'], 1)
        self.assertEqual(receipt['withheldInfrastructureTests'], 1)

    def test_validator_removes_rtt_distance_path_end_and_topology_absence_promotions(self):
        trace, resolved = evidence_fixture()
        capsule = build_full_fidelity_capsule('Explain route anomalies', {
            'kind': 'graph-node', 'entityId': 'host:20.189.172.33',
            'graphRevision': 'graph-exact'}, resolved, trace)
        report = validate_cloud_report({
            'situation': 'The route reaches an Amazon edge node.',
            'anomalies': 'The last responding hop was not the target.',
            'measuredVsInferred': 'RTTs under 40 ms indicate a short-haul path.',
            'assessment': 'There is no evidence of a VPN or long-haul relay.',
            'falsifier': 'A trace would falsify the claim that the path ends at the Comcast edge.',
            'direction': 'Run repeated traceroutes.', 'confidence': .8,
        }, capsule)
        self.assertIn('TRACEROUTE-TERMINATION CLAIM REMOVED', report['situation'])
        self.assertIn('RTT-TO-DISTANCE PROMOTION REMOVED', report['measuredVsInferred'])
        self.assertIn('TOPOLOGY-ABSENCE CLAIM WITHHELD', report['assessment'])
        self.assertIn('TRACEROUTE-TERMINATION CLAIM REMOVED', report['falsifier'])
        self.assertEqual(report['confidence'], .2)
        self.assertTrue(any(item.startswith('RTT_DISTANCE_PROMOTION_REMOVED')
                            for item in report['validationConstraints']))

    def test_flow_validator_bounds_zero_counters_and_repairs_ssdp_falsifier(self):
        capsule = {'flowEvidence': {'flow': {'transport': {
            'src_ip': '10.0.40.162', 'src_port': 49152,
            'dest_ip': '239.255.255.250', 'dest_port': 1900, 'proto': 'udp'}}}}
        report = validate_cloud_report({
            'situation': 'One packet was seen and no return traffic or errors were seen.',
            'anomalies': 'No retransmissions or timeouts occurred.',
            'measuredVsInferred': 'The tuple is observed; SSDP is inferred.',
            'assessment': 'Benign SSDP is plausible.',
            'falsifier': 'A packet on a different destination port or a response packet would challenge it.',
            'direction': 'Capture the next decoded packet.', 'confidence': .8,
        }, capsule)
        self.assertIn('BOUNDED FLOW ABSENCE REFRAMED', report['situation'])
        self.assertIn('outside this summarized flow window remain unmeasured', report['anomalies'])
        self.assertIn('SSDP M-SEARCH', report['falsifier'])
        self.assertIn('SSDP_FALSIFIER_REPAIRED', report['validationConstraints'])
        self.assertEqual(report['confidence'], .45)

    def test_cadence_question_requires_more_than_one_temporal_event(self):
        compatibility = evaluate_evidence_compatibility('Explain the sequence and cadence',
            flow_evidence={'packetDissections': [{'eventId': 'one'}]})
        self.assertFalse(compatibility['compatible'])
        self.assertEqual(compatibility['missing'][0]['class'], 'FLOW_TEMPORAL_DISSECTION')

    @patch('graphops_full_fidelity.request.urlopen', side_effect=TimeoutError('queued'))
    @patch('graphops_full_fidelity.load_ollama_api_key', return_value='test-key')
    def test_cloud_response_start_timeout_is_explicit_and_never_retries_models(self, _key, urlopen):
        with self.assertRaises(OllamaCloudTimeoutError) as raised:
            ask_ollama_cloud({'question': 'bounded test'}, model='gpt-oss:20b', timeout=17)
        self.assertEqual(raised.exception.timeout_seconds, 17)
        self.assertIn('No automatic model retry was attempted', str(raised.exception))
        self.assertEqual(urlopen.call_count, 1)
        request_body = json.loads(urlopen.call_args.args[0].data)
        self.assertEqual(request_body['model'], 'gpt-oss:20b')
        self.assertLessEqual(request_body['options']['num_predict'], 2048)

    def test_cloud_report_parser_accepts_one_fenced_or_reasoning_prefixed_report(self):
        report = {"situation": "Measured route", "anomalies": "Non-monotonic RTT",
                  "measuredVsInferred": "RTT measured; GeoIP inferred", "assessment": "Bounded",
                  "falsifier": "Repeat trace", "direction": "Run MTR", "confidence": .5}
        fenced = "Analysis follows.\n```json\n" + json.dumps(report) + "\n```"
        self.assertEqual(_parse_cloud_report(fenced), report)
        self.assertEqual(_parse_cloud_report("<think>bounded</think>\n" + json.dumps(report)), report)

    def test_cloud_report_parser_rejects_truncated_and_ambiguous_reports(self):
        with self.assertRaisesRegex(OllamaCloudReportError, "no complete seven-field"):
            _parse_cloud_report('{"situation":"truncated"')
        report = {"situation": "A", "anomalies": "B", "measuredVsInferred": "C",
                  "assessment": "D", "falsifier": "E", "direction": "Measure", "confidence": .2}
        second = {**report, "situation": "different"}
        with self.assertRaisesRegex(OllamaCloudReportError, "multiple evidence reports"):
            _parse_cloud_report(json.dumps(report) + "\n" + json.dumps(second))

    def test_guardrails_survive_typographic_punctuation_from_the_model(self):
        """U+2011 in "long‑haul" must not slip an RTT-to-distance promotion past the ceiling."""
        report = {
            "situation": ("The measured RTTs are all in the 0.3–16 ms range, with no dramatic "
                          "increases that would indicate a long‑haul leg or VPN tunnel."),
            "anomalies": "non‑monotonic RTT at hops 9‑11.",
            "measuredVsInferred": "RTT measured; GeoIP inferred.",
            "assessment": "No evidence of a long‑haul leg, VPN, or relay is present.",
            "falsifier": "Repeat the trace from a second vantage.",
            "direction": "Run MTR and compare minimum per-hop RTTs.",
            "confidence": 0.65,
        }
        capsule = {"hostTrace": {"evidenceClasses": {"route": "MEASURED", "geography": "INFERRED"},
                                 "traceroute": {"hops": []}}}
        result = validate_cloud_report(report, capsule)
        constraints = " ".join(result["validationConstraints"])
        self.assertIn("RTT_DISTANCE_PROMOTION_REMOVED", constraints)
        self.assertIn("TOPOLOGY_ABSENCE_INFERENCE_WITHHELD", constraints)
        self.assertLessEqual(result["confidence"], 0.25)
        self.assertNotIn("\u2011", "".join(str(v) for v in result.values()))

    def test_confusable_folding_covers_dashes_quotes_and_zero_width(self):
        folded = _fold_confusable_text(" long\u2011haul \u201cquoted\u201d \u2014 non\u200bmonotonic\u00a0end ")
        self.assertEqual(folded, 'long-haul "quoted" - nonmonotonic end')

    def test_cloud_reasoning_effort_is_bounded_and_disablable(self):
        with patch.dict('os.environ', {}, clear=True):
            self.assertEqual(_cloud_reasoning_effort(), 'low')
        for value, expected in (('HIGH', 'high'), ('medium', 'medium'), ('nonsense', 'low'),
                                ('off', None), ('none', None), ('', 'low')):
            with patch.dict('os.environ', {'OLLAMA_CLOUD_REASONING_EFFORT': value}):
                self.assertEqual(_cloud_reasoning_effort(), expected, value)

    @patch('graphops_full_fidelity.load_ollama_api_key', return_value='test-key')
    def test_cloud_request_bounds_provider_reasoning_against_the_report_budget(self, _key):
        """Reasoning bills against num_predict, so it is bounded on every request."""
        report = {"situation": "A", "anomalies": "B", "measuredVsInferred": "C", "assessment": "D",
                  "falsifier": "E", "direction": "Run MTR", "confidence": .2}
        with patch('graphops_full_fidelity.request.urlopen') as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = json.dumps(
                {'done_reason': 'stop', 'message': {'content': json.dumps(report)}}).encode()
            result = ask_ollama_cloud({'question': 'bounded test'}, model='gpt-oss:20b')
        body = json.loads(urlopen.call_args.args[0].data)
        self.assertEqual(body['think'], 'low')
        self.assertLessEqual(body['options']['num_predict'], 2048)
        self.assertEqual(result['reasoningEffort'], 'low')

    @patch('graphops_full_fidelity.load_ollama_api_key', return_value='test-key')
    def test_truncated_report_is_named_as_a_budget_failure_and_never_completed(self, _key):
        """A report cut off at the ceiling fails closed; no field is inferred to close it."""
        partial = '{"situation":"Hops 1-3 are private_backbone","anomalies":"non_monotonic","assess'
        with patch('graphops_full_fidelity.request.urlopen') as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = json.dumps({
                'done_reason': 'length', 'eval_count': 1600,
                'message': {'content': partial, 'thinking': 'x' * 3544}}).encode()
            with self.assertRaises(OllamaCloudTruncatedReportError) as raised:
                ask_ollama_cloud({'question': 'bounded test'}, model='gpt-oss:20b')
        exc = raised.exception
        self.assertTrue(exc.retryable)
        self.assertEqual(exc.failure_stage, 'OLLAMA_CLOUD_GENERATION_BUDGET')
        self.assertEqual(exc.reasoning_characters, 3544)
        self.assertIn('3544 characters of provider reasoning', str(exc))
        self.assertIsInstance(exc, OllamaCloudReportError)

    @patch('graphops_full_fidelity.load_ollama_api_key', return_value='test-key')
    def test_unparseable_report_that_stopped_normally_keeps_its_original_reason(self, _key):
        """Only a run that actually hit the ceiling may be reported as truncated."""
        with patch('graphops_full_fidelity.request.urlopen') as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = json.dumps({
                'done_reason': 'stop', 'message': {'content': 'I cannot answer that.'}}).encode()
            with self.assertRaises(OllamaCloudReportError) as raised:
                ask_ollama_cloud({'question': 'bounded test'}, model='gpt-oss:20b')
        self.assertNotIsInstance(raised.exception, OllamaCloudTruncatedReportError)
        self.assertIn('no complete seven-field', raised.exception.reason)
        self.assertFalse(raised.exception.retryable)

    @patch('graphops_full_fidelity.load_ollama_api_key', return_value='test-key')
    def test_report_complete_at_the_ceiling_is_still_accepted(self, _key):
        """done_reason=length is not itself a rejection when the report actually closed."""
        report = {"situation": "A", "anomalies": "B", "measuredVsInferred": "C", "assessment": "D",
                  "falsifier": "E", "direction": "Run MTR", "confidence": .2}
        with patch('graphops_full_fidelity.request.urlopen') as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = json.dumps(
                {'done_reason': 'length', 'message': {'content': json.dumps(report)}}).encode()
            result = ask_ollama_cloud({'question': 'bounded test'}, model='gpt-oss:20b')
        self.assertEqual(result['report']['situation'], 'A')

    @patch('graphops_full_fidelity.load_ollama_api_key', return_value='test-key')
    def test_model_without_reasoning_control_retries_same_model_without_think(self, _key):
        """Dropping an unsupported parameter is capability negotiation, not redisclosure."""
        report = {"situation": "A", "anomalies": "B", "measuredVsInferred": "C", "assessment": "D",
                  "falsifier": "E", "direction": "Run MTR", "confidence": .2}
        rejection = error.HTTPError('https://ollama.com/api/chat', 400, 'Bad Request', {},
                                    io.BytesIO(json.dumps({'error': 'model does not support thinking'}).encode()))
        accepted = MagicMock()
        accepted.__enter__.return_value.read.return_value = json.dumps(
            {'done_reason': 'stop', 'message': {'content': json.dumps(report)}}).encode()
        with patch('graphops_full_fidelity.request.urlopen',
                   side_effect=[rejection, accepted]) as urlopen:
            result = ask_ollama_cloud({'question': 'bounded test'}, model='no-think:1b')
        self.assertEqual(urlopen.call_count, 2)
        first, second = (json.loads(call.args[0].data) for call in urlopen.call_args_list)
        self.assertEqual(first['think'], 'low')
        self.assertNotIn('think', second)
        self.assertEqual(first['model'], second['model'], 'the capsule must not move models')
        self.assertEqual(first['messages'], second['messages'], 'the capsule must be identical')
        self.assertEqual(result['reasoningEffort'], 'unsupported_by_model')

    @patch('graphops_full_fidelity.load_ollama_api_key', return_value='test-key')
    def test_unrelated_rejection_is_not_retried_and_keeps_its_diagnosis(self, _key):
        """A body read during think-negotiation must not erase the real provider reason."""
        rejection = error.HTTPError('https://ollama.com/api/chat', 400, 'Bad Request', {},
                                    io.BytesIO(json.dumps({'error': 'prompt is too long'}).encode()))
        with patch('graphops_full_fidelity.request.urlopen', side_effect=rejection) as urlopen:
            with self.assertRaisesRegex(RuntimeError, 'exceeded the model context window'):
                ask_ollama_cloud({'question': 'bounded test'}, model='gpt-oss:20b')
        self.assertEqual(urlopen.call_count, 1)

    @patch('graphops_full_fidelity.ask_ollama_cloud',
           side_effect=OllamaCloudTruncatedReportError(1600, 3544))
    @patch('scythe_orchestrator._graphops_directive_authorized', return_value=True)
    def test_endpoint_reports_budget_exhaustion_as_a_retryable_stage(self, _authorized, _ask_cloud):
        trace, resolved = evidence_fixture()
        _HOST_TRACE_EVIDENCE['trace-truncated'] = {
            'capturedAt': time.time(), 'result': trace, 'resolved': resolved,
        }
        response = app.test_client().post('/api/graphops/conversation/cloud-full-fidelity', json={
            'mode': 'cloud-full-fidelity', 'question': 'Explain this path',
            'evidenceId': 'trace-truncated', 'acknowledgeExactDisclosure': True,
            'selection': {'kind': 'graph-node', 'entityId': 'host:20.189.172.33',
                          'graphRevision': 'graph-exact'},
        })
        self.assertEqual(response.status_code, 502)
        payload = response.get_json()
        self.assertEqual(payload['failureStage'], 'OLLAMA_CLOUD_GENERATION_BUDGET')
        self.assertTrue(payload['retryable'])
        self.assertFalse(payload['partialReportAccepted'])
        self.assertFalse(payload['automaticModelRetry'])
        self.assertEqual(payload['generationBudgetTokens'], 1600)

    @patch('graphops_full_fidelity.ask_ollama_cloud', side_effect=OllamaCloudTimeoutError(15))
    @patch('scythe_orchestrator._graphops_directive_authorized', return_value=True)
    def test_endpoint_returns_structured_retryable_cloud_timeout(self, _authorized, _ask_cloud):
        trace, resolved = evidence_fixture()
        _HOST_TRACE_EVIDENCE['trace-timeout'] = {
            'capturedAt': time.time(), 'result': trace, 'resolved': resolved,
        }
        response = app.test_client().post('/api/graphops/conversation/cloud-full-fidelity', json={
            'mode': 'cloud-full-fidelity', 'question': 'Explain this path',
            'evidenceId': 'trace-timeout', 'acknowledgeExactDisclosure': True,
            'selection': {'kind': 'graph-node', 'entityId': 'host:20.189.172.33',
                          'graphRevision': 'graph-exact'},
        })
        self.assertEqual(response.status_code, 504)
        payload = response.get_json()
        self.assertTrue(payload['retryable'])
        self.assertEqual(payload['failureStage'], 'OLLAMA_CLOUD_RESPONSE_START')
        self.assertEqual(payload['deadlineSeconds'], 15)
        self.assertFalse(payload['automaticModelRetry'])

    @patch('graphops_full_fidelity.ask_ollama_cloud',
           side_effect=OllamaCloudReportError('no complete seven-field JSON report was found'))
    @patch('scythe_orchestrator._graphops_directive_authorized', return_value=True)
    def test_endpoint_reports_provider_report_validation_stage(self, _authorized, _ask_cloud):
        trace, resolved = evidence_fixture()
        _HOST_TRACE_EVIDENCE['trace-invalid-report'] = {
            'capturedAt': time.time(), 'result': trace, 'resolved': resolved,
        }
        response = app.test_client().post('/api/graphops/conversation/cloud-full-fidelity', json={
            'mode': 'cloud-full-fidelity', 'question': 'Explain this path',
            'evidenceId': 'trace-invalid-report', 'acknowledgeExactDisclosure': True,
            'selection': {'kind': 'graph-node', 'entityId': 'host:20.189.172.33',
                          'graphRevision': 'graph-exact'},
        })
        self.assertEqual(response.status_code, 502)
        payload = response.get_json()
        self.assertEqual(payload['failureStage'], 'OLLAMA_CLOUD_REPORT_VALIDATION')
        self.assertTrue(payload['providerResponseReceived'])
        self.assertFalse(payload['retryable'])
        self.assertFalse(payload['automaticModelRetry'])

    @patch('graphops_full_fidelity.ask_ollama_cloud')
    @patch('scythe_orchestrator._graphops_directive_authorized', return_value=True)
    def test_endpoint_requires_acknowledgement_and_matching_server_evidence(self, _authorized, ask_cloud):
        trace, resolved = evidence_fixture()
        _HOST_TRACE_EVIDENCE['trace-test'] = {
            'capturedAt': time.time(), 'result': trace, 'resolved': resolved,
        }
        body = {'mode': 'cloud-full-fidelity', 'question': 'Explain this path',
                'evidenceId': 'trace-test', 'selection': {
                    'kind': 'graph-node', 'entityId': 'host:20.189.172.33',
                    'graphRevision': 'graph-exact'}}
        response = app.test_client().post(
            '/api/graphops/conversation/cloud-full-fidelity', json=body)
        self.assertEqual(response.status_code, 400)
        ask_cloud.assert_not_called()

        ask_cloud.return_value = {'model': 'gpt-oss:20b', 'report': {
            'situation': 'Measured route', 'anomalies': 'None',
            'measuredVsInferred': 'RTT measured; geography inferred',
            'assessment': 'Bounded', 'falsifier': 'Repeat trace',
            'direction': 'Measure again', 'confidence': .7}}
        response = app.test_client().post(
            '/api/graphops/conversation/cloud-full-fidelity',
            json={**body, 'acknowledgeExactDisclosure': True})
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload['ollamaRoute'], 'OLLAMA_CLOUD_FULL_FIDELITY')
        self.assertEqual(payload['disclosureReceipt']['disclosed']['exactIpAddresses'], 3)
        self.assertFalse(payload['directiveExecution'])
        outbound = ask_cloud.call_args.args[0]
        self.assertEqual(outbound['hostTrace']['target'], '20.189.172.33')

        response = app.test_client().post(
            '/api/graphops/conversation/cloud-full-fidelity', json={**body,
                'acknowledgeExactDisclosure': True,
                'selection': {**body['selection'], 'graphRevision': 'graph-wrong'}})
        self.assertEqual(response.status_code, 409)


GOOD_REPORT = {"situation": "A", "anomalies": "B", "measuredVsInferred": "C", "assessment": "D",
               "falsifier": "E", "direction": "Run MTR", "confidence": .2}


def mistral_reply(content, finish_reason="stop"):
    return json.dumps({"choices": [{"finish_reason": finish_reason,
                                    "message": {"content": content}}]}).encode()


class MistralProviderTests(unittest.TestCase):
    def test_key_file_accepts_bare_key_or_named_line_and_env_wins(self):
        for text in ("test-secret\n", "# c\nMISTRAL_API_KEY=test-secret\n",
                     'MISTRAL_API_KEY="test-secret"\n', "OTHER=x\ntest-secret\n"):
            with tempfile.NamedTemporaryFile("w", encoding="utf-8") as handle:
                handle.write(text)
                handle.flush()
                with patch.dict(os.environ, {"MISTRAL_API_KEY_FILE": handle.name}, clear=True):
                    self.assertEqual(load_mistral_api_key(), "test-secret", text)
        with patch.dict(os.environ, {"MISTRAL_API_KEY": "from-env",
                                     "MISTRAL_API_KEY_FILE": "/nonexistent"}, clear=True):
            self.assertEqual(load_mistral_api_key(), "from-env")
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(load_mistral_api_key())

    def test_no_default_credential_path_is_read_implicitly(self):
        with patch.dict(os.environ, {}, clear=True), patch("builtins.open") as opened:
            self.assertIsNone(load_mistral_api_key())
        opened.assert_not_called()

    @patch("graphops_full_fidelity.load_mistral_api_key", return_value="test-key")
    def test_request_goes_to_the_fixed_mistral_origin_with_bounded_budget(self, _key):
        with patch("graphops_full_fidelity.request.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = mistral_reply(
                json.dumps(GOOD_REPORT))
            result = ask_mistral({"question": "bounded test"})
        sent = urlopen.call_args.args[0]
        self.assertEqual(sent.full_url, "https://api.mistral.ai/v1/chat/completions")
        self.assertEqual(sent.get_header("Authorization"), "Bearer test-key")
        body = json.loads(sent.data)
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertEqual(body["model"], "mistral-small-latest")
        self.assertLessEqual(body["max_tokens"], 2048)
        self.assertNotIn("test-key", json.dumps(result))
        self.assertEqual(result["model"], "mistral-small-latest")

    @patch("graphops_full_fidelity.load_mistral_api_key", return_value=None)
    def test_missing_key_is_refused_before_any_network_call(self, _key):
        with patch("graphops_full_fidelity.request.urlopen") as urlopen:
            with self.assertRaisesRegex(RuntimeError, "Mistral API key is unavailable"):
                ask_mistral({"question": "x"})
        urlopen.assert_not_called()

    @patch("graphops_full_fidelity.load_mistral_api_key", side_effect=OSError("/secret/path"))
    def test_unreadable_key_file_does_not_leak_its_path(self, _key):
        with self.assertRaises(RuntimeError) as raised:
            ask_mistral({"question": "x"})
        self.assertNotIn("/secret/path", str(raised.exception))

    @patch("graphops_full_fidelity.load_mistral_api_key", return_value="test-key")
    def test_http_failures_are_named_without_echoing_the_provider_body(self, _key):
        for code, expected in ((401, "credential was rejected"), (402, "payment required"), (429, "rate limit"),
                               (404, "model is unavailable"), (500, "request was rejected")):
            err = error.HTTPError("u", code, "m", {}, io.BytesIO(b'{"message":"echo-me"}'))
            with patch("graphops_full_fidelity.request.urlopen", side_effect=err):
                with self.assertRaises(RuntimeError) as raised:
                    ask_mistral({"question": "x"})
            self.assertIn(expected, str(raised.exception))
            self.assertIn("Mistral", str(raised.exception))
            self.assertNotIn("echo-me", str(raised.exception))

    @patch("graphops_full_fidelity.load_mistral_api_key", return_value="test-key")
    def test_timeout_and_truncation_name_mistral_not_ollama(self, _key):
        with patch("graphops_full_fidelity.request.urlopen", side_effect=TimeoutError()):
            with self.assertRaises(OllamaCloudTimeoutError) as raised:
                ask_mistral({"question": "x"})
        self.assertIn("Mistral", str(raised.exception))
        self.assertNotIn("Ollama", str(raised.exception))
        with patch("graphops_full_fidelity.request.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = mistral_reply(
                '{"situation": "cut', "length")
            with self.assertRaises(OllamaCloudTruncatedReportError) as raised:
                ask_mistral({"question": "x"})
        self.assertIn("MISTRAL_MAX_TOKENS", str(raised.exception))
        self.assertNotIn("Ollama", str(raised.exception))

    @patch("graphops_full_fidelity.load_mistral_api_key", return_value="test-key")
    def test_unparseable_report_that_stopped_normally_is_not_called_truncated(self, _key):
        with patch("graphops_full_fidelity.request.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = mistral_reply("prose")
            with self.assertRaises(OllamaCloudReportError) as raised:
                ask_mistral({"question": "x"})
        self.assertNotIsInstance(raised.exception, OllamaCloudTruncatedReportError)
        self.assertIn("Mistral", str(raised.exception))

    def test_capsule_and_receipt_name_the_actual_destination(self):
        trace, resolved = evidence_fixture()
        selection = {"kind": "graph-node", "entityId": "host:20.189.172.33",
                     "graphRevision": "graph-exact"}
        ollama = build_full_fidelity_capsule("q", selection, resolved, trace)
        mistral = build_full_fidelity_capsule("q", selection, resolved, trace, provider="mistral")
        self.assertIn("OLLAMA CLOUD", ollama["boundary"])
        self.assertIn("MISTRAL", mistral["boundary"])
        self.assertNotIn("OLLAMA", mistral["boundary"])
        receipt = disclosure_receipt(mistral, "mistral-small-latest", "mistral")
        self.assertEqual((receipt["destination"], receipt["endpoint"], receipt["route"]),
                         ("MISTRAL", "https://api.mistral.ai", "MISTRAL_FULL_FIDELITY"))
        default = disclosure_receipt(ollama, "gpt-oss:20b")
        self.assertEqual((default["destination"], default["route"]),
                         ("OLLAMA_CLOUD", "OLLAMA_CLOUD_FULL_FIDELITY"))

    @patch("graphops_full_fidelity.ask_ollama_cloud")
    @patch("graphops_full_fidelity.ask_mistral")
    @patch("scythe_orchestrator._graphops_directive_authorized", return_value=True)
    def test_endpoint_routes_by_provider_and_still_requires_acknowledgement(
            self, _authorized, ask_mistral_mock, ask_ollama_mock):
        trace, resolved = evidence_fixture()
        _HOST_TRACE_EVIDENCE['trace-test'] = {
            'capturedAt': time.time(), 'result': trace, 'resolved': resolved}
        body = {'mode': 'cloud-full-fidelity', 'question': 'Explain this path',
                'evidenceId': 'trace-test', 'provider': 'mistral', 'selection': {
                    'kind': 'graph-node', 'entityId': 'host:20.189.172.33',
                    'graphRevision': 'graph-exact'}}
        url = '/api/graphops/conversation/cloud-full-fidelity'
        client = app.test_client()
        self.assertEqual(client.post(url, json=body).status_code, 400)
        self.assertEqual(client.post(url, json={**body, 'provider': 'other',
                                                'acknowledgeExactDisclosure': True}).status_code, 400)
        ask_mistral_mock.assert_not_called()
        ask_mistral_mock.return_value = {'model': 'mistral-small-latest', 'report': GOOD_REPORT}
        response = client.post(url, json={**body, 'acknowledgeExactDisclosure': True})
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload['provider'], 'mistral')
        self.assertEqual(payload['route'], 'MISTRAL_FULL_FIDELITY')
        self.assertNotIn('ollamaRoute', payload)
        self.assertEqual(payload['disclosureReceipt']['destination'], 'MISTRAL')
        self.assertIn('MISTRAL', ask_mistral_mock.call_args.args[0]['boundary'])
        ask_ollama_mock.assert_not_called()


class GeoPhysicsCapsuleTests(unittest.TestCase):
    def test_capsule_carries_the_contradiction_facts_and_the_prompt_explains_them(self):
        from geo_physics import check_hops
        from graphops_full_fidelity import _SYSTEM_PROMPT
        trace, resolved = evidence_fixture()
        hops = [{'hop': 1, 'ip': '1.1.1.1', 'rtt_ms': 2.0, 'geo': {'lat': 42.9, 'lon': -78.9, 'city': 'Buffalo'}},
                {'hop': 2, 'ip': '2.2.2.2', 'rtt_ms': 2.0, 'geo': {'lat': 32.8, 'lon': -96.8, 'city': 'Dallas'}}]
        trace['traceroute']['hops'], trace['geoPhysics'] = check_hops(hops)
        selection = {'kind': 'graph-node', 'entityId': 'host:20.189.172.33', 'graphRevision': 'graph-exact'}
        capsule = build_full_fidelity_capsule('q', selection, resolved, trace)
        frames = capsule['hostTrace']['traceroute']['hops']
        flagged = [h for h in frames if h.get('geo_physically_impossible')]
        self.assertEqual(len(flagged), 1)
        self.assertEqual(flagged[0]['geo_check']['status'], 'CONTRADICTED')
        self.assertTrue(flagged[0]['geo_check']['conflicts'])
        self.assertEqual(capsule['hostTrace']['geoPhysics']['evidenceClass'], 'DERIVED_INFERENCE')
        self.assertIn('geo_physically_impossible', _SYSTEM_PROMPT)
        self.assertIn('NOT_REFUTED means only that no conflict was found', _SYSTEM_PROMPT)


class HostTraceGeoPhysicsEndpointTests(unittest.TestCase):
    @patch('scythe_orchestrator._proxy_post')
    @patch('scythe_orchestrator._proxy_post_with_status')
    @patch('scythe_orchestrator._get_primary_instance_port', return_value=1234)
    @patch('scythe_orchestrator._graphops_directive_authorized', return_value=True)
    def test_host_trace_flags_contradicted_claims_and_keeps_them_off_the_geo_path(
            self, _authorized, _port, resolve, proxy):
        from scythe_orchestrator import _HOST_TRACE_CACHE
        _HOST_TRACE_CACHE.clear()
        _trace, resolved = evidence_fixture()
        resolve.return_value = (resolved, 200)
        hops = [{'hop': 1, 'ip': '1.1.1.1', 'rtt_ms': 2.0, 'geo': {'lat': 42.9, 'lon': -78.9, 'city': 'Buffalo'}},
                {'hop': 2, 'ip': '2.2.2.2', 'rtt_ms': 2.0, 'geo': {'lat': 32.8, 'lon': -96.8, 'city': 'Dallas'}},
                {'hop': 3, 'ip': '3.3.3.3', 'rtt_ms': 90.0, 'geo': {'lat': 50.7, 'lon': 3.2, 'city': 'Wattrelos'}}]
        proxy.side_effect = lambda port, path, body=None, timeout=0: (
            {'status': 'ok', 'rtt_avg_ms': 90.0} if path.endswith('probe') else
            {'status': 'ok', 'hops': [dict(h) for h in hops]})
        response = app.test_client().post('/api/graphops/host-trace', json={
            'entityId': 'host:20.189.172.33', 'graphRevision': 'graph-exact', 'maxHops': 20})
        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        flagged = [h['hop'] for h in result['traceroute']['hops'] if h.get('geo_physically_impossible')]
        self.assertEqual(len(flagged), 1)
        self.assertEqual(result['geoPhysics']['contradictedHops'], flagged)
        on_path = {h['hop']: h for h in result['geoPath']}
        self.assertEqual(sorted(on_path), [1, 2, 3])
        self.assertNotIn('geo', on_path[flagged[0]])
        self.assertNotIn('lat', on_path[flagged[0]])
        self.assertTrue(on_path[flagged[0]]['geo_physically_impossible'])
        unflagged = [n for n in (1, 2, 3) if n != flagged[0]]
        for number in unflagged:
            self.assertIn('geo', on_path[number])
        # the claim itself stays in the evidence, flagged, so the operator and the model can see what was refuted
        kept = next(h for h in result['traceroute']['hops'] if h['hop'] == flagged[0])
        self.assertIn('geo', kept)
        self.assertEqual(kept['geo_check']['status'], 'CONTRADICTED')


class VantageBoundDisclosureTests(unittest.TestCase):
    """From the configured probe position to the GraphOps capsule: the contradiction is kept, the position
    and every probe-to-claim distance are not."""
    LAT, LON = 42.87654, -78.81234          # distinctive, so a leak of the position cannot hide in other data

    @patch('scythe_orchestrator._proxy_post')
    @patch('scythe_orchestrator._proxy_post_with_status')
    @patch('scythe_orchestrator._get_primary_instance_port', return_value=1234)
    @patch('scythe_orchestrator._graphops_directive_authorized', return_value=True)
    def test_vantage_refutations_reach_the_capsule_without_ranging_the_probe(
            self, _authorized, _port, resolve, proxy):
        import json as _json
        import os
        from geo_physics import haversine_km
        from scythe_orchestrator import _HOST_TRACE_CACHE
        _HOST_TRACE_CACHE.clear()
        _trace, resolved = evidence_fixture()
        resolve.return_value = (resolved, 200)
        # Three claims too far from the probe for their RTT, each at its own distinct place, plus one that is fine.
        far = {1: ('Dallas', 32.7767, -96.7970, 3.9), 2: ('Denver', 39.7392, -104.9903, 6.0),
               3: ('Seattle', 47.6062, -122.3321, 9.0)}
        hops = [{'hop': n, 'ip': f'10.77.0.{n}', 'rtt_ms': r, 'geo': {'lat': la, 'lon': lo, 'city': c}}
                for n, (c, la, lo, r) in far.items()]
        hops.append({'hop': 4, 'ip': '10.77.0.4', 'rtt_ms': 20.0,
                     'geo': {'lat': 40.7128, 'lon': -74.0060, 'city': 'New York'}})
        proxy.side_effect = lambda port, path, body=None, timeout=0: (
            {'status': 'ok', 'rtt_avg_ms': 20.0} if path.endswith('probe') else
            {'status': 'ok', 'hops': [dict(h) for h in hops]})
        env = {'SCYTHE_PROBE_VANTAGE_LAT': str(self.LAT), 'SCYTHE_PROBE_VANTAGE_LON': str(self.LON),
               'SCYTHE_PROBE_VANTAGE_ACCURACY_KM': '7.25', 'SCYTHE_PROBE_VANTAGE_ID': 'test-egress-v1'}
        with patch.dict(os.environ, env):
            response = app.test_client().post('/api/graphops/host-trace', json={
                'entityId': 'host:20.189.172.33', 'graphRevision': 'graph-exact', 'maxHops': 20})
        self.assertEqual(response.status_code, 200)
        result = response.get_json()

        # Local result: the contradiction, with the exact distances kept as local analytic evidence.
        self.assertEqual(result['geoPhysics']['vantageContradictedHops'], [1, 2, 3])
        self.assertEqual(result['geoPhysics']['vantageConfigId'], 'test-egress-v1')
        local = {h['hop']: h for h in result['traceroute']['hops']}
        self.assertEqual(local[4]['geo_check']['status'], 'NOT_REFUTED')
        distances = {}
        for number, (_c, la, lo, _r) in far.items():
            bound = local[number]['geo_check']['vantage_bound']
            self.assertTrue(bound['refuted'])
            self.assertGreater(bound['distance_km'], bound['max_km'])
            distances[number] = haversine_km(self.LAT, self.LON, la, lo)

        # Capsule: the contradiction survives, the ranging data does not.
        selection = {'kind': 'graph-node', 'entityId': 'host:20.189.172.33', 'graphRevision': 'graph-exact'}
        capsule = build_full_fidelity_capsule('q', selection, resolved, result)
        frames = {h['hop']: h for h in capsule['hostTrace']['traceroute']['hops']}
        for number in far:
            check = frames[number]['geo_check']
            self.assertEqual(check['status'], 'CONTRADICTED')
            self.assertIn('VANTAGE_BOUND', check['basis'])
            self.assertEqual(set(check['vantage_bound']), {'refuted', 'light_limit_km'})
            self.assertTrue(check['vantage_bound']['refuted'])
        self.assertEqual(capsule['hostTrace']['geoPhysics']['vantageContradictedHops'], [1, 2, 3])
        blob = _json.dumps(capsule)
        # (hop-to-hop `distance_km` in pairwise conflicts is legitimate and says nothing about the probe)
        for needle in (str(self.LAT), str(self.LON), '7.25'):
            self.assertNotIn(needle, blob, needle)
        for number, distance in distances.items():
            local_bound = local[number]['geo_check']['vantage_bound']
            for value in (distance, local_bound['distance_km'], local_bound['max_km'],
                          local_bound['distance_km'] - local_bound['max_km']):
                self.assertNotIn(f'{value:.1f}', blob, f'hop {number}: {value}')
        # What the model is told matches what it is given.
        from graphops_full_fidelity import _SYSTEM_PROMPT
        self.assertIn('light_limit_km', _SYSTEM_PROMPT)
        self.assertNotIn('gives that distance and limit', _SYSTEM_PROMPT)


def _trace_102_67_165_90():
    """The 2026-12-13 trace to 102.67.165.90 (Dallas / New York / Dar es Salaam / Johannesburg claims)."""
    from geo_physics import check_hops
    dallas, ny = (32.7767, -96.7970), (40.7128, -74.0060)
    dar, jb = (-6.7924, 39.2083), (-26.2041, 28.0473)
    rows = [(6, .61, dallas), (7, 10.25, ny), (8, 3.96, dallas), (9, 6.45, dallas), (10, 10.03, dallas),
            (11, 72.46, dallas), (12, 249.83, dar), (16, 243.24, dar), (20, 241.29, jb)]
    hops = [{'hop': n, 'ip': f'10.9.9.{n}', 'rtt_ms': r, 'geo': {'lat': c[0], 'lon': c[1], 'city': 'x'}}
            for n, r, c in rows]
    hops, summary = check_hops(hops)
    for hop in hops:
        if hop['hop'] == 7:
            hop['physics_anomaly'] = {'type': 'vpn_tunnel', 'evidence_class': 'DERIVED_INFERENCE'}
        if hop['hop'] == 16:
            hop['physics_anomaly'] = {'type': 'relay_chain', 'from': 11, 'actual_km': 2463.2, 'max_km': 81.8,
                                      'evidence_class': 'DERIVED_INFERENCE'}
    trace, resolved = evidence_fixture()
    trace['traceroute']['hops'], trace['geoPhysics'] = hops, summary
    selection = {'kind': 'graph-node', 'entityId': 'host:20.189.172.33', 'graphRevision': 'graph-exact'}
    return build_full_fidelity_capsule('q', selection, resolved, trace)


def _report(**fields):
    base = {'situation': 'S', 'anomalies': 'A', 'measuredVsInferred': 'M', 'assessment': 'B',
            'falsifier': 'Repeat the traceroute with MTR and compare minimum per-hop RTTs.',
            'direction': 'Run repeated fixed-flow traceroutes or MTR and compare minimum RTTs.',
            'confidence': .9}
    return {**base, **fields}


class GeoPhysicsLabelAndGuardTests(unittest.TestCase):
    def test_capsule_exposes_the_two_checks_under_different_names(self):
        capsule = _trace_102_67_165_90()
        frames = {h['hop']: h for h in capsule['hostTrace']['traceroute']['hops']}
        self.assertNotIn('physics_anomaly', frames[7])
        self.assertEqual(frames[7]['differential_rtt_anomaly']['type'], 'vpn_tunnel')
        self.assertEqual(frames[16]['differential_rtt_anomaly']['type'], 'relay_chain')
        self.assertTrue(frames[7]['geo_physically_impossible'])
        self.assertNotIn('geo_physically_impossible', frames[16])
        self.assertNotIn('differential_rtt_anomaly', frames[6])

    def test_prompt_separates_the_checks(self):
        from graphops_full_fidelity import _SYSTEM_PROMPT
        self.assertIn('differential_rtt_anomaly', _SYSTEM_PROMPT)
        self.assertNotIn('Physics anomalies are', _SYSTEM_PROMPT)
        self.assertIn('Never present one check', _SYSTEM_PROMPT)
        self.assertIn('never name the probe', _SYSTEM_PROMPT)

    def test_the_real_mistral_report_loses_the_conflict_geophysics_never_found(self):
        capsule = _trace_102_67_165_90()
        report = validate_cloud_report(_report(
            situation=("Measured traceroute shows two GeoIP contradictions under speed-of-light bounds: "
                       "hop 7 (62.115.118.122) conflicts with hop 6 (207.162.196.105) and hop 8, and hop 16 "
                       "(105.16.9.89) conflicts with hop 11 (154.54.94.46). Physics anomalies flag hop 7."),
            anomalies=("Two GeoIP contradictions: hop 7 vs hop 6/8 (distance 2205.7 km vs max 1677.9 km) and "
                       "hop 16 vs hop 11 (distance 2463.2 km vs max 81.8 km).")), capsule)
        for key in ('situation', 'anomalies'):
            self.assertIn('GEO-PHYSICS ATTRIBUTION REMOVED', report[key])
            self.assertIn('hop 6 vs hop 7; hop 7 vs hop 8', report[key])
        self.assertIn('GEO_PHYSICS_ATTRIBUTION_REMOVED:SITUATION,ANOMALIES', report['validationConstraints'])
        self.assertLessEqual(report['confidence'], .35)

    def test_correct_statements_about_the_listed_pairs_are_left_alone(self):
        capsule = _trace_102_67_165_90()
        text = ("The speed-of-light check found a GeoIP conflict: hop 7 conflicts with hop 6 and hop 8, "
                "so at least one claim of each pair is wrong.")
        report = validate_cloud_report(_report(situation=text, anomalies="hop 8 vs hop 7 contradict under "
                                               "the speed-of-light bound."), capsule)
        self.assertEqual(report['situation'], text)
        self.assertNotIn('GEO-PHYSICS', report['anomalies'])
        self.assertFalse([c for c in report['validationConstraints'] if c.startswith('GEO_PHYSICS')])

    def test_differential_rtt_wording_about_other_hops_is_not_a_geophysics_claim(self):
        capsule = _trace_102_67_165_90()
        text = ("Hop 16 shows a relay_chain differential RTT anomaly against hop 11 (actual_km 2463.2 vs "
                "max_km 81.8), a separate check from geoPhysics.")
        report = validate_cloud_report(_report(situation=text), capsule)
        self.assertEqual(report['situation'], text)

    def test_misdefining_not_refuted_is_replaced_and_correct_definitions_survive(self):
        capsule = _trace_102_67_165_90()
        bad = ("The physics anomaly suggests a GeoIP inconsistency, but NOT_REFUTED means at least one "
               "claim in the pair is wrong, not which one.")
        report = validate_cloud_report(_report(assessment=bad), capsule)
        self.assertIn('GEO-PHYSICS STATUS MISSTATED', report['assessment'])
        self.assertIn('GEO_PHYSICS_STATUS_MISSTATED:ASSESSMENT', report['validationConstraints'])
        for good in ("NOT_REFUTED means no conflict was found for that claim; it is not confirmation.",
                     "A NOT_REFUTED hop is not shown to be wrong, and it is not confirmed either.",
                     "NOT_REFUTED does not mean the location is wrong."):
            report = validate_cloud_report(_report(assessment=good), capsule)
            self.assertEqual(report['assessment'], good)

    def test_no_geophysics_pairs_means_any_stated_pair_is_removed(self):
        trace, resolved = evidence_fixture()
        capsule = build_full_fidelity_capsule('q', {'kind': 'graph-node', 'entityId': 'host:20.189.172.33',
                                                    'graphRevision': 'graph-exact'}, resolved, trace)
        report = validate_cloud_report(_report(
            situation="The speed-of-light bound shows hop 3 conflicts with hop 5."), capsule)
        self.assertIn('It lists: no conflicting hop pair', report['situation'])


class HostTraceBusyInstanceTests(unittest.TestCase):
    @patch('scythe_orchestrator.time.sleep')
    @patch('scythe_orchestrator._proxy_post_with_status')
    @patch('scythe_orchestrator._get_primary_instance_port', return_value=1234)
    @patch('scythe_orchestrator._graphops_directive_authorized', return_value=True)
    def test_a_busy_instance_gets_one_patient_retry_then_a_retryable_refusal(
            self, _authorized, _port, resolve, sleep):
        body = {'entityId': 'host:20.189.172.33', 'graphRevision': 'graph-exact', 'maxHops': 20}
        resolve.return_value = (None, 502)
        response = app.test_client().post('/api/graphops/host-trace', json=body)
        self.assertEqual(response.status_code, 503)
        payload = response.get_json()
        self.assertTrue(payload['retryable'])
        self.assertIn('snapshot', payload['error'])
        self.assertIn('no trace was started', payload['error'])
        self.assertEqual(resolve.call_count, 2)
        self.assertEqual([call.kwargs['timeout'] for call in resolve.call_args_list], [15, 30])
        sleep.assert_called_once_with(3)

    @patch('scythe_orchestrator.time.sleep')
    @patch('scythe_orchestrator._proxy_post')
    @patch('scythe_orchestrator._proxy_post_with_status')
    @patch('scythe_orchestrator._get_primary_instance_port', return_value=1234)
    @patch('scythe_orchestrator._graphops_directive_authorized', return_value=True)
    def test_a_slow_first_answer_is_recovered_by_the_retry_and_a_prompt_one_is_not_retried(
            self, _authorized, _port, resolve, proxy, sleep):
        from scythe_orchestrator import _HOST_TRACE_CACHE
        _trace, resolved = evidence_fixture()
        proxy.side_effect = lambda port, path, body=None, timeout=0: (
            {'status': 'ok', 'rtt_avg_ms': 5.0} if path.endswith('probe') else
            {'status': 'ok', 'hops': [{'hop': 1, 'ip': '1.1.1.1', 'rtt_ms': 5.0}]})
        body = {'entityId': 'host:20.189.172.33', 'graphRevision': 'graph-exact', 'maxHops': 20}
        _HOST_TRACE_CACHE.clear()
        resolve.side_effect = [(None, 502), (resolved, 200)]
        self.assertEqual(app.test_client().post('/api/graphops/host-trace', json=body).status_code, 200)
        self.assertEqual(resolve.call_count, 2)
        _HOST_TRACE_CACHE.clear()
        resolve.reset_mock(side_effect=True)
        resolve.return_value = (resolved, 200)
        self.assertEqual(app.test_client().post('/api/graphops/host-trace', json=body).status_code, 200)
        self.assertEqual(resolve.call_count, 1)


if __name__ == '__main__':
    unittest.main()
