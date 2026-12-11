'use strict';
// Node twin of validate_envelope() in capture_infrastructure_sidecar.py: the builder re-checks the sidecar file before embedding it.
const crypto = require('crypto');
const SCHEMA = 'scythe.infrastructure-sidecar.v1';
function validateEnvelope(env) {
  if (!env || typeof env !== 'object' || env.schema !== SCHEMA) return ['schema is not ' + SCHEMA];
  const acq = env.acquisition || {}, text = env.responseText, out = [];
  if (typeof text !== 'string') return ['responseText missing'];
  if (crypto.createHash('sha256').update(text, 'utf8').digest('hex') !== acq.responseSha256) out.push('responseText does not match acquisition.responseSha256');
  if (Buffer.byteLength(text, 'utf8') !== acq.responseBytes) out.push('responseBytes mismatch');
  try { const b = JSON.parse(text); if (!b || b.schemaVersion !== 'graphops.infrastructure.v1') out.push('response is not graphops.infrastructure.v1'); } catch (e) { out.push('responseText is not JSON'); }
  return out;
}
module.exports = { SCHEMA, validateEnvelope };
