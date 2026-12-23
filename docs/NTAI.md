It fits **very well, but not as a replacement for the NIST anchors in #624**. The NTIA GitHub organization looks more valuable as the architectural backbone for turning SCYTHE’s “configured vantage + sanity check” into a real **sensor provenance / measurement-attestation subsystem**.

The biggest find is [`NTIA/scos-actions`](https://github.com/NTIA/scos-actions). Its SCOS action model explicitly includes `sync_gps`, whose job is to **“query the GPS and synchronize time and location.”** The same stack has acquisition actions for FFT and IQ, calibration interfaces, hardware abstractions, and SigMF metadata generation. [`NTIA/scos-sensor`](https://github.com/NTIA/scos-sensor) is a reference implementation of IEEE 802.15.22.3 SCOS and exposes authorized capability discovery, scheduled actions, and resulting measurements.

That maps almost suspiciously well onto what SCYTHE has been building.

### Where it belongs relative to #623 / #624

Right now the chain is roughly:

```text
SCYTHE_PROBE_VANTAGE_LAT/LON
          │
          ▼
configured claim
          │
          ├── #624 NTP/ICMP anchor self-test
          │      └─ "is this configuration physically contradicted?"
          │
          ▼
#623 speed-of-light GeoIP bound
          │
          ▼
hop GeoIP contradiction
```

The NTIA approach suggests a better long-term structure:

```text
                    VANTAGE ATTESTATION
                           │
       ┌───────────────────┼────────────────────┐
       │                   │                    │
       ▼                   ▼                    ▼
 CONFIGURED            GNSS / GPS          RTT ANCHORS
 lat/lon claim       local measurement     #624 NTP/ICMP
       │                   │                    │
       └──────────────┬────┴────────────────────┘
                      ▼
             Vantage Evidence Record
                      │
           ┌──────────┴───────────┐
           ▼                      ▼
      #623 network             RF capture
     physics checks          provenance/SigMF
```

In other words, I would eventually rename the conceptual layer from **`vantage_selftest`** to something like **`vantage_attestation`** or **`sensor_position_evidence`**.

#624 becomes one provider:

```text
RTT_ANCHOR_CONSISTENCY
```

while a GPS-backed NTIA/SCOS-style measurement becomes another:

```text
GNSS_POSITION_MEASUREMENT
```

Those two have very different epistemic strengths and should not be collapsed into one boolean.

For example:

```json
{
  "vantageEvidence": {
    "configuredId": "dedirock-egress-v1",
    "positionSource": "CONFIGURED",
    "attestations": [
      {
        "type": "RTT_ANCHOR_CONSISTENCY",
        "status": "NOT_REFUTED",
        "evidenceClass": "DERIVED_INFERENCE"
      },
      {
        "type": "GNSS_POSITION",
        "status": "AVAILABLE",
        "evidenceClass": "MEASURED"
      }
    ]
  }
}
```

That distinction matters. **NTP RTT can disprove a location but cannot prove one. GPS can actually supply a position observation**, subject to receiver integrity and antenna conditions.

The especially relevant NTIA pieces I found are:

- [`NTIA/scos-sensor`](https://github.com/NTIA/scos-sensor) — sensor API/reference architecture: discover capabilities, schedule actions, acquire results.
- [`NTIA/scos-actions`](https://github.com/NTIA/scos-actions) — reusable measurement actions, including FFT/IQ acquisition, Y-factor calibration, hardware monitoring, and critically **GPS location/time synchronization**.
- [`NTIA/sigmf-ns-ntia`](https://github.com/NTIA/sigmf-ns-ntia) — NTIA extensions to SigMF covering algorithms, diagnostics, emitters, environment, SCOS, sensors, and waveforms.
- [`NTIA/sdrcalibrator`](https://github.com/NTIA/sdrcalibrator) — automated SDR calibration work, including an RTL-SDR path.
- [`NTIA/Spectrum-Cartography`](https://github.com/NTIA/Spectrum-Cartography) — Synthetic Aperture Passive Source Localization, explicitly attempting passive localization of an unknown transmitter from sensor data.
- [`NTIA/itm`](https://github.com/NTIA/itm) and [`NTIA/p528`](https://github.com/NTIA/p528) — propagation-model implementations that belong farther down the RF inference stack.

There are three especially attractive SCYTHE integrations.

**First: steal the SCOS measurement/action abstraction, not necessarily their entire runtime.** SCOS Sensor's model of “capability → authorized action → resultant data” maps very naturally onto SCYTHE's existing lifecycle and approval machinery. Your SDR operations could eventually expose something conceptually like:

```text
capability:
    gps_position
    acquire_iq
    acquire_fft
    calibrate
    monitor_sensor

proposal
    ↓
approval where required
    ↓
SCOS-compatible action adapter
    ↓
observation
    ↓
SCYTHE provenance
```

That would give SCYTHE a standards-adjacent hardware boundary instead of growing a homebrew zoo of SDR-specific calls.

**Second: NTIA SigMF is probably the more immediate win.** `sigmf-ns-ntia` is explicitly designed to prevent the metadata “bitrot” that happens when recorded signal data becomes detached from capture conditions. That is nearly tailor-made for your catalogue, antenna-on observations, load captures, dataset releases, and eventually the Hugging Face corpus.

Your current SCYTHE evidence record could begin carrying a SigMF projection such as:

```text
capture
 ├── receiver identity
 ├── sample rate
 ├── center frequency
 ├── gain
 ├── calibration revision
 ├── sensor location provenance
 ├── clock provenance
 ├── antenna state
 ├── environment
 ├── algorithm revision
 └── SCYTHE observation / mission IDs
```

The interesting part is that **the exact sensitive sensor location does not necessarily need to travel with every exported artifact**. Internally, the authoritative SigMF record can retain it, while the SCYTHE bundle uses your existing disclosure projection to publish only an opaque sensor/vantage ID.

That is the same privacy principle we just enforced on #623.

**Third: `sdrcalibrator` attacks one of SCYTHE's still-annoying loose ends.** NTIA explicitly says its SDR calibrator was demonstrated with RTL-SDR as well as other SDRs, and its setup calibration measures noise floor, equivalent noise bandwidth, and correction factors through the RF chain.

That deserves a serious comparison with the unfinished XTR calibration work. Rather than inventing every procedure ourselves, I would evaluate whether SCYTHE can either:

1. call NTIA's calibration machinery directly,
2. implement a compatible subset, or
3. at minimum emit calibration metadata that looks like their model.

That could turn:

```text
gain = 20.7 dB
```

into something more defensible:

```text
requested_gain_db
actual/calibrated_response
frequency-dependent correction
noise-floor characterization
ENBW
receiver serial
calibration procedure revision
calibration artifact digest
```

That would materially improve the evidentiary quality of the RF catalogue.

There is also an interesting longer-term bridge to [`NTIA/Spectrum-Cartography`](https://github.com/NTIA/Spectrum-Cartography). That repo implements **Synthetic Aperture Passive Source Localization**, specifically localization of an unknown emitter using measurements at sensors. That lands almost directly in the family of RF tomography / moving-sensor work you've been exploring.

But I would keep that completely separate from #624:

```text
#624
network probe position integrity
        │
        └── "where did this IP measurement originate?"

Spectrum Cartography
RF emitter localization
        │
        └── "where might this RF source physically be?"
```

Mixing those two would turn the evidence model into spaghetti wearing a lab coat.

One subtle but important observation: **NTIA gives us a better answer to the fail-open question I raised on #624.** A sensor should publish capability and health state separately from results. Thus SCYTHE should probably distinguish:

```text
VANTAGE_CONFIGURED
VANTAGE_ATTESTATION_AVAILABLE
VANTAGE_ATTESTATION_NOT_CHECKED
VANTAGE_ATTESTATION_CONTRADICTED
```

rather than making “couldn't contact anchors” implicitly equivalent to permission to use the configured vantage.

I would model the gate approximately as:

```python
if no_configured_vantage:
    use_pairwise_only()

elif gps_attestation_is_current:
    use_vantage(gps_position)

elif anchors_are_configured:
    if anchor_test == NOT_REFUTED:
        use_configured_vantage()
    else:
        # CONTRADICTED or NOT_CHECKED
        use_pairwise_only()

else:
    # legacy mode
    use_configured_vantage_with_explicit_unverified_status()
```

That gives you a graceful migration path rather than making #624 suddenly mandatory.

The result is a fairly compelling architecture:

```text
             SCYTHE SENSOR TRUST STACK

 L0  Hardware identity
     RTL serial / receiver / antenna / clock

 L1  Calibration
     NTIA sdrcalibrator-compatible evidence

 L2  Position & time
     GNSS / SCOS sync_gps
     configured location
     #624 anchor consistency

 L3  Acquisition
     SCOS-style scheduled FFT / IQ actions

 L4  Recording provenance
     SigMF + NTIA namespaces

 L5  Physical inference
     #623 c-bound
     ITM / P.528 propagation
     tomography / SAPSL

 L6  Investigation
     Hypergraph / GraphOps / SCYTHE

 L7  Disclosure
     private exact sensor state
     → bounded/public evidence projection
```

That is substantially stronger than treating NTIA as merely “another source of anchors.”

**My next architectural move would be to open a small SCYTHE issue called something like `NTIA/SCOS interoperability and sensor provenance profile`, not dump any of this into #624.** Keep #624 narrow and fix its NIST rate limiting + fail-closed semantics. Then use the NTIA issue to evaluate four concrete imports: **SCOS action semantics, `sync_gps`, NTIA SigMF namespaces, and SDR calibration provenance.**

That could become the standards-oriented spine underneath a surprising amount of SCYTHE.


The more I dig into NTIA’s stack, the more I think there is a useful dividing line:

**SCYTHE should not become SCOS. SCYTHE should become able to _speak SCOS/SigMF at the sensor boundary_.**

That preserves SCYTHE’s stronger governance, investigation, hypergraph, provenance, and inference model while borrowing a mature vocabulary for the boring-but-critical physical facts underneath it.

A good target would be a **SCYTHE Sensor Provenance Profile v0.1**.

| SCYTHE concern | NTIA concept | What I’d do |
|---|---|---|
| Receiver identity | `ntia-sensor:Sensor` / `SignalAnalyzer` | Adopt |
| Antenna / preselector / amplifier / filter chain | `Sensor`, `Preselector`, `RFPath` | Adopt |
| Receiver settings | `SiganSettings` | Map |
| Calibration | `Calibration` | Strongly adopt |
| Capture location | SigMF `core:geolocation` | Internal authoritative field, disclosure-controlled |
| GPS-derived location/time | SCOS `sync_gps` | Add as an attestation provider |
| Sensor diagnostics | `ntia-diagnostics` | Selectively adopt |
| IQ/FFT capture metadata | SigMF + NTIA extensions | Export/import |
| Action scheduling | SCOS actions | Translate into SCYTHE lifecycle—not copy wholesale |
| Approval / authority | SCYTHE lifecycle | Keep SCYTHE-native |
| Investigation / hypergraph | SCYTHE | Keep SCYTHE-native |
| Disclosure projection | SCYTHE GraphOps | Keep SCYTHE-native |

The calibration portion is particularly juicy. NTIA's `ntia-sensor` namespace already has fields for **calibrated gain, noise figure, 1 dB compression point, ENBW, mean noise power, calibration reference point, temperature, and calibration timestamp**. It also distinguishes **sensor calibration** from **signal-analyzer calibration**. That is considerably richer than a lot of SDR projects' traditional scientific method of writing “gain=20” in a README and praying to Maxwell.

For SCYTHE, the immediate transformation would be something like this.

```json
{
  "sensor": {
    "sensor_id": "scythe-xtr-14530058",
    "receiver": {
      "manufacturer": "NooElec",
      "model": "NESDR SMArt XTR",
      "tuner": "E4000"
    },
    "rf_path": "antenna_direct"
  },

  "capture": {
    "center_frequency_hz": 445050000,
    "sample_rate_hz": 2400000,
    "requested_gain_db": 20.7
  },

  "calibration": {
    "status": "UNVERIFIED",
    "reference": "receiver_input",
    "calibration_artifact": null
  }
}
```

Then eventually:

```json
{
  "calibration": {
    "status": "MEASURED",
    "datetime": "2027-01-...",
    "reference": "receiver_input",
    "gain_db": 20.43,
    "enbw_hz": 2381000,
    "mean_noise_power_dbm": -96.7,
    "temperature_c": 24.8,
    "procedure": "scythe-ntia-cal-v1",
    "artifact_sha256": "..."
  }
}
```

That gives downstream analysis something critically different from:

> receiver gain was configured to 20.7 dB

Namely:

> the capture used a receiver configured to 20.7 dB; its applicable calibration artifact measured X under Y conditions at Z reference point.

That is a much stronger scientific statement.

## The really important idea: separate position from position confidence

#623/#624 currently have an implicit hierarchy:

```text
configured vantage
       ↓
anchor self-test
       ↓
use / don't use
```

I would replace that conceptually with an evidence aggregator:

```text
                  VANTAGE EVIDENCE

             configured position
                    │
                    ▼
            CONFIGURED_CLAIM
                    │
       ┌────────────┼──────────────┐
       │            │              │
       ▼            ▼              ▼
     GNSS       RTT anchors    operator/site
  measurement     #624         declaration
       │            │              │
       └────────────┼──────────────┘
                    ▼
          VANTAGE ASSESSMENT
                    │
       ┌────────────┼─────────────┐
       ▼            ▼             ▼
   VERIFIED*    NOT_REFUTED   CONTRADICTED
```

I put an asterisk on `VERIFIED` because even GNSS deserves qualifications. Better vocabulary might actually be:

```text
MEASURED_POSITION_AVAILABLE
CONFIGURED_POSITION_NOT_REFUTED
CONFIGURED_POSITION_CONTRADICTED
POSITION_NOT_CHECKED
```

That fits SCYTHE’s evidence discipline much better.

And NTIA has already supplied a natural provider for the first state. In `scos-actions`, `SyncGps` explicitly queries the GPS, synchronizes system time to GPS time, obtains latitude/longitude/height, and emits a location-completed event.

That means the future interface could look like:

```python
class VantageEvidenceProvider:
    def observe(self) -> VantageObservation:
        ...
```

Implementations:

```text
ConfiguredVantageProvider
RttAnchorProvider
GnssProvider
ScosGpsProvider
OperatorDeclaredSiteProvider
```

Each returns evidence rather than authority.

Then policy decides whether the position may drive #623.

That distinction is very SCYTHE-ish:

```text
measurement ≠ authorization
evidence ≠ policy
policy ≠ execution
```

## This also gives Gate D a better hardware analogue

There is an interesting symmetry with your lifecycle model.

Today, a software mutation can have:

```text
proposal → approval → execution → receipt
```

A physical observation could similarly have:

```text
declaration
    ↓
sensor-state receipt
    ↓
acquisition
    ↓
capture receipt
    ↓
analysis
```

The **sensor-state receipt** could bind:

```json
{
  "sensor_definition_sha512": "...",
  "rf_path": "antenna_direct",
  "receiver_serial": "...",
  "antenna_state": "CONNECTED",
  "vantage_config_id": "site-mukilteo-v3",
  "position_evidence": "GNSS_MEASURED",
  "calibration_revision": "xtr-cal-2027-01",
  "software_revision": "45130b29...",
  "action_spec_sha256": "...",
  "observed_at": "..."
}
```

Then your capture manifest hashes that receipt.

Now if someone asks later:

> Was this 445.05 MHz observation acquired with the terminated receiver or antenna attached?

You aren't relying on prose in a run log.

The capture is cryptographically chained to the state declaration.

That concept would fit your existing SCYTHE evidence chain extremely well.

## NTIA's `sensor_sha512` is worth stealing

Their sensor namespace includes `sensor_sha512`, defined as a hash of the sensor definition.

That could solve a very practical SCYTHE problem: hardware configurations change without necessarily changing the logical sensor name.

Instead of:

```text
sensor = XTR
```

you get:

```text
sensor_id = xtr-01
sensor_definition_digest =
    SHA512(
        receiver
        + antenna
        + preselector
        + rf_path
        + hardware revisions
    )
```

So:

```text
XTR + terminated load
```

and

```text
XTR + antenna
```

could intentionally resolve to different RF-path configurations even though the receiver serial is identical.

That gives you a clean hierarchy:

```text
physical receiver
    ↓
sensor definition
    ↓
RF path
    ↓
calibration
    ↓
capture
```

I like that much better than making “antenna-on,” “load-fitted,” and “terminated” into increasingly exotic filename suffixes.

## SigMF becomes the exchange envelope, not the SCYTHE database

This distinction is important.

I would **not** remodel SCYTHE's internal data model around SigMF.

SigMF is excellent for:

```text
signal recording
+
capture metadata
+
sensor metadata
+
annotations
```

SCYTHE has additional concepts:

```text
Mission
Session
ObservationSet
evidence class
provenance graph
approval
proposal
operator
hypergraph entity
derived inference
disclosure projection
```

Trying to shoehorn those into SigMF would eventually produce metadata lasagna.

Instead:

```text
SCYTHE database
     │
     ├── internal evidence model
     │
     └── export adapter
             ↓
        SigMF / NTIA
```

and reciprocally:

```text
SigMF dataset
     ↓
validation
     ↓
SCYTHE import adapter
     ↓
ObservationSet
```

That's commercially interesting too.

A SCYTHE-compatible sensor would not need to run SCYTHE.

It could just produce a standards-conforming package.

That opens an interoperability surface:

```text
USRP
Tek RSA
RTL-SDR
custom FPGA receiver
SCOS sensor
remote research sensor
        │
        ▼
 SigMF/NTIA package
        │
        ▼
      SCYTHE
```

That is a much more marketable architecture than “install our whole stack on every sensor.”

## There is a beautiful match to the finite-dataset work

This is where it gets more interesting.

You recently built separation between:

```text
development
validation
confirmation
```

with a pre-registration spec and exposure ledger.

Imagine every observation set also had immutable sensor provenance:

```text
ObservationSet
 ├── stage
 ├── acquisition manifest
 ├── sensor_definition_sha512
 ├── calibration artifact digest
 ├── RF-path ID
 ├── site/vantage evidence
 ├── software revision
 └── raw-data digest
```

Now when you partition a dataset by site, you're not just partitioning labels.

You can ask:

```text
Did development and confirmation
use the same receiver?
same RF path?
same calibration regime?
same antenna configuration?
same site-definition revision?
same software?
```

That opens up some quite serious experimental controls.

For example:

> confirmation reproduced the feature on independent sites but not an independent receiver.

Or:

> apparent replication spans receivers but both observations share the same antenna/preselector chain.

Those are exactly the hidden dependencies that make RF datasets treacherous.

## NTIA diagnostics could become an exclusion gate

I would not ingest all of `ntia-diagnostics`; that would be metadata maximalism for its own sake.

But a subset is extremely useful:

```text
receiver overload
temperature
clock/time source
software version
sensor uptime
storage health
GPS state
calibration age
```

Imagine acquisition producing:

```text
CAPTURE_ACCEPTED
```

or:

```text
CAPTURE_QUARANTINED:
    RECEIVER_OVERLOAD
```

or:

```text
CAPTURE_QUALITY_WARNING:
    CALIBRATION_STALE
```

This starts to blur into a **sensor observability plane**.

Which is good.

SCYTHE has invested heavily in software authority and lifecycle correctness. The next frontier is ensuring the physical sensor isn't quietly lying because its ADC is clipping, calibration is stale, clock drifted, or somebody swapped an antenna.

Software governance with ungoverned hardware is an impressively expensive way to obtain precise nonsense.

## `sdrcalibrator` deserves its own experiment

I would not integrate it immediately.

I would run a compatibility experiment.

Take one XTR and one known calibration setup and compare:

```text
SCYTHE current measurements
vs.
NTIA sdrcalibrator outputs
```

Specifically compare whether we can obtain useful:

```text
gain correction
noise floor
ENBW
frequency-dependent response
temperature association
reference-plane declaration
```

Then produce:

```text
SCYTHE ↔ NTIA calibration mapping report
```

No modification to production.

No automatic correction.

No recalculation of existing evidence.

Just determine whether the NTIA model covers the evidence we need.

If successful, the next step would be a **calibration artifact registry**.

Something like:

```text
calibration/
  xtr-01/
    2027-01-04/
      calibration.json
      raw/
      manifest.json
      sha256sums.txt
```

with:

```json
{
  "schema": "scythe.sensor-calibration.v1",
  "compatibleWith": [
    "ntia-sensor:v2.0.0"
  ],
  "receiver": "xtr-01",
  "referencePlane": "receiver_input",
  "validity": {
    "from": "...",
    "conditions": {}
  }
}
```

## And then there's Spectrum Cartography

This one is farther out, but extremely relevant.

NTIA's `Spectrum-Cartography` repository implements **Synthetic Aperture Passive Source Localization**.

The conceptual jump is:

```text
ordinary direction finding:
multiple simultaneous spatial sensors

synthetic aperture:
sensor moves
+
measurements at known poses
+
coherent/statistical processing
=
effective larger aperture
```

That intersects with your moving sensor / tomography thinking.

Once SCYTHE has trustworthy:

```text
sensor position
capture time
RF calibration
receiver state
capture metadata
```

then location-dependent RF observations become much more scientifically useful.

That is why the boring provenance work matters.

You cannot really do defensible RF cartography when:

```text
position maybe
time probably
gain 20.7-ish
antenna I think
```

But with SCOS/SigMF-style metadata:

```text
pose(t)
calibration(t)
RF path(t)
capture(t)
```

you can begin treating observations as samples of a spatial field.

Then the hypergraph could eventually represent:

```text
EmitterCandidate
   │
   ├── Observation@Pose1
   ├── Observation@Pose2
   ├── Observation@Pose3
   │
   └── DerivedLocalizationSurface
```

Not:

```text
"transmitter is here"
```

but:

```text
candidate likelihood surface
+
assumptions
+
algorithm revision
+
observations that generated it
```

That fits SCYTHE far better.

## I would make the implementation plan five slices

1. **S0 — Sensor Provenance Schema, metadata only.** Define `scythe.sensor-provenance.v1`, map it to `ntia-sensor`, add no acquisition behavior, and preserve existing data unchanged. The output should include sensor identity, RF path, calibration reference, position evidence type, software revision, and digests.

2. **S1 — SigMF companion export.** Given an existing SCYTHE capture, generate `.sigmf-meta` alongside it. Do not alter raw IQ. Validate the generated metadata against the applicable SigMF/NTIA schemas.

3. **S2 — Vantage evidence provider interface.** Refactor #624's anchor logic behind a provider API. Existing behavior remains `RTT_ANCHOR_CONSISTENCY`. Add no GPS hardware yet.

4. **S3 — Calibration compatibility experiment.** Evaluate `NTIA/sdrcalibrator` against the XTR workflow and produce a crosswalk. No calibration corrections are applied automatically.

5. **S4 — SCOS adapter prototype.** Implement one read-only capability discovery path and one synthetic/mock acquisition action against SCOS Sensor. Keep it outside the existing MCP mutation path until the authority mapping is explicitly designed.

The licensing situation is also unusually favorable for experimentation. The `NTIA/scos-sensor` repository's release notice says it was developed by NTIA federal employees, states that the U.S. government work is not subject to U.S. copyright protection, and grants broad worldwide rights for NTIA-held rights, while asking modified versions to identify changes and acknowledge NTIA. That greatly reduces the licensing friction of adapting concepts or code compared with the usual dependency swamp. [NTIA SCOS Sensor license](https://github.com/NTIA/scos-sensor/blob/master/LICENSE.md)

If I were opening the umbrella issue, I would title it:

**`Sensor provenance and NTIA SCOS/SigMF interoperability`**

And the acceptance criterion would be delightfully conservative:

> SCYTHE can describe an existing RF capture using a versioned sensor-provenance record and generate a standards-compatible SigMF/NTIA metadata projection without altering the capture, changing current analysis results, exposing withheld sensor location, or introducing new hardware authority.

That is a very good S0 because it buys interoperability while changing almost nothing operationally.

And it sets up something bigger: **SCYTHE stops being an application attached to an SDR and starts becoming an evidence system into which standards-speaking sensors can plug.** That architectural distinction could matter a lot more than #624 itself.


Here’s the product-level proposal I’d use as the basis for the first implementation slices.

# SCYTHE Sensor Trust UX

## Product concept

The Sensor Trust experience turns every SCYTHE acquisition into a defensible chain:

**Who measured it → with what hardware → from where → under what calibration → under what authority → what was actually observed → what was inferred later.**

The operator should not have to assemble provenance manually. SCYTHE should continuously build the evidence chain while exposing only the decisions that require human judgment.

The primary interaction model is:

**Trust → Acquire → Verify → Analyze → Package**

NTIA SCOS and SigMF sit underneath this workflow as interoperability standards. SCYTHE remains the orchestration, governance, evidence, investigation, and disclosure layer.

---

# 1. Primary User Experience

## Mission Hub

A mission gains a new **Sensors** section alongside the existing investigation, evidence, governance, and graph views.

The mission header might look like:

```text
MISSION: Hwy-99 RF Investigation
PHASE: 1 — Observation
AUTHORITY: RECEIVE / PASSIVE ONLY

Sensors      Evidence      Hypergraph      Findings      Approvals
   3             192            84              6             0

Sensor Trust
──────────────────────────────────────────────────────────────
XTR-01       ● READY        Calibration: CURRENT
                          Position: MEASURED
                          RF Path: ANTENNA_DIRECT

RTL-V5       ● RETIRED      Hardware fault recorded

Remote-07    ◐ LIMITED      Calibration: UNKNOWN
                          Position: NOT REFUTED
                          Source: SCOS
```

The important UX principle is that **sensor readiness is not binary**.

SCYTHE should report why a sensor can or cannot support a particular claim.

For example:

```text
READY FOR
✓ spectrum occupancy
✓ relative amplitude comparison
✓ frequency measurement

NOT READY FOR
✕ calibrated absolute power
✕ precision localization
```

That is far more useful than a generic green checkmark.

---

# 2. Sensor Detail Page

Selecting a sensor opens a structured trust view.

```text
NESDR SMArt XTR — XTR-01

TRUST STATUS
● READY FOR CURRENT MISSION

Identity
────────────────────────────
Receiver        NESDR SMArt XTR
Tuner           E4000
Serial          ...
Definition      sensor-def:9c41...
Hardware state  CONNECTED

RF Path
────────────────────────────
Path            antenna_direct
Antenna         rooftop-whip-01
Preselector     none
Load            none
Digest          rfpath:77a3...

Calibration
────────────────────────────
Status          CURRENT
Performed       2027-01-04
Reference       receiver input
Gain correction available
ENBW measured
Artifact        cal:a14e...

Position & Time
────────────────────────────
Configured      site-mukilteo-v3
GNSS            AVAILABLE
RTT self-test   NOT_REFUTED
Clock           GNSS disciplined
Position age    14 sec

Diagnostics
────────────────────────────
Overload        false
Temperature     31.2 °C
Stream          LIVE
Sample loss     none detected
```

Below that should be a **claim-support matrix**:

| Claim | Support |
|---|---|
| Signal existed at this sensor | Strong |
| Frequency | Strong |
| Relative power | Strong |
| Absolute received power | Calibrated |
| Sensor position | Measured |
| Emitter position | Not directly established |
| Transmitter identity | Not established |

This prevents a common analytical failure: turning good sensor provenance into unjustified conclusions about the emitter.

---

# 3. Sensor Trust Scorecard

Avoid a single numerical “trust score.” It looks scientific while hiding which assumption failed.

Use independent dimensions:

```text
IDENTITY       ● VERIFIED
RF PATH        ● DECLARED + HASHED
CALIBRATION    ● CURRENT
POSITION       ● MEASURED
TIME           ● SYNCHRONIZED
DIAGNOSTICS    ● HEALTHY
AUTHORITY      ● PERMITTED
DATA CHAIN     ● INTACT
```

Each field has:

```text
status
evidence class
source
timestamp
expiration/freshness
artifact digest
```

For example:

```json
{
  "position": {
    "status": "MEASURED",
    "evidenceClass": "OBSERVED",
    "provider": "GNSS",
    "observedAt": "...",
    "accuracyM": 8.2
  }
}
```

versus:

```json
{
  "position": {
    "status": "NOT_REFUTED",
    "evidenceClass": "DERIVED_INFERENCE",
    "provider": "RTT_ANCHOR_CONSISTENCY"
  }
}
```

The UI should make those visibly different.

---

# 4. Capture Planner

The operator should create an acquisition by describing the intended evidence, not by starting with SDR knobs.

Example:

```text
NEW OBSERVATION

Purpose
[ Test whether the 445.05 MHz feature persists antenna-on ]

Evidence requirement
○ Detection only
● Relative amplitude comparison
○ Calibrated absolute power
○ Localization-capable observation

Sensor
[XTR-01]

SCYTHE determines prerequisites:

✓ Sensor identified
✓ Antenna path declared
✓ Position suitable
✓ Calibration suitable
✓ Stream live
✓ Mission permits passive RF acquisition

Acquisition parameters
Center frequency    445.050 MHz
Sample rate         2.4 MS/s
Gain                20.7 dB
Duration            30 s

[Review Observation Plan]
```

This lets SCYTHE reason backward from the scientific question.

If the operator selects:

```text
Calibrated absolute power
```

but calibration is missing, SCYTHE can say:

```text
BLOCKED

The selected sensor has no applicable absolute-power
calibration for this RF path.

Available alternatives:

• Acquire as RELATIVE_AMPLITUDE only
• Select another calibrated sensor
• Perform calibration under a separate procedure
```

That is much better than allowing the acquisition and discovering three weeks later that the numbers cannot support the claim.

---

# 5. Preflight / Sensor-State Receipt

Before acquisition, SCYTHE freezes a compact state receipt.

```text
OBSERVATION PREFLIGHT

Mission          Hwy-99 RF Investigation
Sensor           XTR-01
Sensor Def       9c41...
RF Path          antenna_direct / 77a3...
Calibration      cal:a14e...
Position         GNSS_MEASURED
Time             GNSS_SYNC
Software         SCYTHE 4f19...
Parameters       acquisition:889d...

Authority
PASSIVE_RF_ACQUISITION
Phase 1
No approval required

Stop Conditions
✓ stream stops
✓ sensor disappears
✓ RF path changes
✓ position state changes
✓ three consecutive acquisition failures

[Start Observation]
```

Starting creates:

```text
sensor_state_receipt
```

That receipt becomes immutable provenance for every capture produced under it.

---

# 6. Live Acquisition UX

During collection the operator should see **evidence integrity**, not just a waterfall.

```text
OBSERVATION 0142
LIVE — 00:18 / 00:30

Signal
██████████████████████

Sensor integrity
Identity        ✓
RF path         ✓ unchanged
Calibration     ✓ applicable
Position        ✓ unchanged
Clock           ✓ synchronized
Overload        ✓ false
Dropped samples ✓ none

Observation state
CAPTURING

[Stop]
```

If something changes:

```text
⚠ RF PATH STATE CHANGED

Expected:
antenna_direct

Observed:
unknown

Acquisition halted automatically.

18.4 seconds preserved.
Capture classified:

INCOMPLETE — SENSOR_STATE_CHANGED
```

Do not silently continue.

---

# 7. Post-Capture Verification

Immediately after acquisition:

```text
CAPTURE COMPLETE

Raw IQ
sha256    8e4c...
size      247 MB

Sensor receipt
sha256    4fa7...

Metadata
SigMF     VALID
NTIA      VALID

Integrity
✓ raw capture digest
✓ acquisition receipt
✓ sensor definition
✓ calibration binding
✓ mission binding
✓ ObservationSet binding

Evidence classification
MEASURED_OBSERVATION

Eligible analyses
✓ spectral analysis
✓ signal-family analysis
✓ relative amplitude
✓ frequency stability

Not eligible
✕ emitter geolocation from this observation alone
```

This is where SigMF becomes useful without making the operator care about SigMF internals.

A small advanced menu can offer:

```text
Export
SCYTHE Evidence Bundle
SigMF Package
NTIA-compatible SigMF Package
Manifest Only
```

---

# 8. Investigation / Hypergraph Integration

Captures should automatically appear as provenance-bearing observations.

The graph should distinguish physical infrastructure from observations.

```text
                     EmitterCandidate:445050
                              │
                     DERIVED_ASSOCIATION
                              │
             ┌────────────────┴───────────────┐
             │                                │
       Observation:142                  Observation:181
             │                                │
        CAPTURED_BY                       CAPTURED_BY
             │                                │
          XTR-01                           Remote-07
             │                                │
       OBSERVED_AT                       OBSERVED_AT
             │                                │
       Vantage:MUK-3                    Vantage:SEA-2
```

Selecting an observation should expose:

```text
Observed facts
Derived facts
Assumptions
Sensor state
Calibration
Position evidence
Analysis history
```

This keeps raw observation provenance separate from subsequent inference.

---

# 9. Position / Vantage UX

The #623/#624 functionality belongs here.

Instead of presenting:

```text
Vantage: PASS
```

show:

```text
POSITION EVIDENCE

Configured position
site-dedirock-v1

Evidence
────────────────────────────
GNSS             unavailable

RTT anchors
3 configured
3 answered
0 contradicted
0 tight

Assessment
CONFIGURED POSITION NOT REFUTED

This does NOT verify the configured position.

Suitability
✓ GeoIP physical-impossibility screening
△ precise geographic inference
```

If an anchor contradicts it:

```text
POSITION CONTRADICTION

Configured position cannot coexist with at least one
trusted anchor RTT under the physical propagation bound.

Vantage-dependent inference DISABLED.

Pairwise GeoIP checks remain available.
```

The operator can investigate without the system making an unsupported location claim.

---

# 10. Remote SCOS Sensor Workflow

A remote standards-speaking sensor should feel almost native.

```text
ADD SENSOR

○ Local SDR
● SCOS-compatible sensor
○ Imported SigMF dataset
○ Offline evidence package
```

After connection:

```text
REMOTE SENSOR DISCOVERED

SCOS-07

Capabilities
✓ IQ acquisition
✓ FFT acquisition
✓ GPS sync
✓ signal analyzer diagnostics
✓ calibration metadata

Local SCYTHE authority
READ / DISCOVER       ALLOWED
ACQUIRE               REQUIRES PROPOSAL
CHANGE CONFIGURATION  BLOCKED — PHASE 0
```

The key design rule:

**Remote capability never implies SCYTHE authority.**

SCOS says:

```text
sensor can perform action X
```

SCYTHE separately says:

```text
this mission permits operator Y to request action X
```

That preserves your MCP governance model.

---

# 11. Imported Dataset Workflow

For existing SigMF datasets:

```text
IMPORT SIGNAL DATASET

[ select *.sigmf-meta ]

Validation
✓ SigMF structure valid
✓ NTIA namespaces recognized
✓ data file digest matches

Sensor provenance
Sensor         recognized
Calibration    present
Geolocation    present
Diagnostics    partial

SCYTHE mapping
Mission        [Select]
Session        [Create imported session]
ObservationSet [Create]

Evidence status
IMPORTED_MEASUREMENT

[Import]
```

SCYTHE should never quietly upgrade imported metadata into locally verified facts.

The provenance display should say:

```text
SOURCE_ASSERTED
```

unless independently verified.

---

# 12. Calibration Workflow

Calibration should be its own controlled workflow.

```text
SENSOR → CALIBRATION

XTR-01

Current calibration
NONE

[Create Calibration Experiment]
```

The experiment wizard:

```text
Reference plane
● receiver input
○ antenna connector
○ complete RF path

Procedure
● SCYTHE/NTIA compatibility profile
○ existing SCYTHE procedure
○ external calibration import

Required equipment
✓ DUT
✓ signal generator
✓ power reference
○ RF switch optional
```

Execution produces:

```text
calibration artifact
raw measurements
procedure revision
equipment identities
environment
result
digest
```

The calibration isn't merely written into a database.

It becomes an immutable artifact referenced by captures.

---

# 13. Calibration Applicability UX

One calibration must not magically apply forever.

SCYTHE evaluates applicability:

```text
CALIBRATION APPLICABILITY

Calibration cal:a14e

Receiver match         ✓
RF path match          ✓
Frequency coverage     ✓
Gain setting           ✓
Temperature envelope   △
Age                    ✓

Result
APPLICABLE_WITH_WARNING
```

This is enormously useful later for scientific analysis.

---

# 14. Capture Quality States

I would standardize the states as:

```text
ACCEPTED
ACCEPTED_WITH_WARNING
QUARANTINED
INCOMPLETE
REJECTED
```

Examples:

```text
ACCEPTED
All declared prerequisites remained valid.

ACCEPTED_WITH_WARNING
Sensor temperature exceeded calibration envelope.

QUARANTINED
Receiver overload occurred during capture.

INCOMPLETE
Device disconnected after 17 seconds.

REJECTED
Data digest failed verification.
```

The raw evidence should generally still be preserved when safe to do so.

The status governs what claims can rely upon it.

---

# 15. Major Use Cases

## Use Case A — Routine antenna-on observation

Operator wants to determine whether a known feature persists with the antenna connected.

Workflow:

```text
Mission
→ Choose XTR-01
→ Select "relative amplitude observation"
→ Sensor Trust preflight
→ Acquire
→ Integrity verification
→ Add to ObservationSet
→ Compare with terminated/load measurements
```

No need for calibrated absolute power.

---

## Use Case B — Confirmatory dataset acquisition

A pre-registered confirmation experiment requires measurements that have not influenced development.

SCYTHE binds:

```text
preregistration digest
+
sensor definition
+
acquisition specification
+
capture digest
```

to the ObservationSet.

The interface warns if:

```text
sensor configuration changed
calibration changed
site group violates partition
analysis code does not match sealed spec
```

---

## Use Case C — Remote sensor acquisition

An analyst needs a measurement from a remote SCOS sensor.

```text
Discover remote capabilities
→ construct requested action
→ SCYTHE lifecycle proposal
→ approval if required
→ execution
→ ingest returned SigMF
→ verify
→ ObservationSet
```

The remote sensor never becomes an uncontrolled hardware backdoor.

---

## Use Case D — GeoIP physical-consistency analysis

User runs a host trace.

SCYTHE evaluates:

```text
configured vantage
+
vantage evidence
+
measured RTT
+
GeoIP claims
```

If position is adequately supported:

```text
PAIRWISE + VANTAGE bounds
```

If not:

```text
PAIRWISE only
```

The result says why.

---

## Use Case E — Mobile RF survey

A vehicle, drone, or walking operator collects multiple observations.

Each capture has:

```text
pose
time
sensor state
calibration
RF path
```

SCYTHE can then create:

```text
spatial observation field
```

and later feed a localization/tomography engine.

This is where the NTIA Spectrum Cartography work becomes relevant.

---

## Use Case F — Imported third-party RF evidence

An external researcher provides SigMF.

SCYTHE:

```text
validates
→ imports
→ marks metadata as SOURCE_ASSERTED
→ preserves original digests
→ maps into ObservationSet
→ allows independent analysis
```

No pretending SCYTHE personally witnessed the acquisition.

---

## Use Case G — Receiver replacement

XTR-01 dies and XTR-02 replaces it.

The mission immediately shows:

```text
SENSOR CHANGE

Previous observations:
sensor-definition A

New observations:
sensor-definition B

Cross-device comparison requires:
△ calibration normalization
```

This prevents accidental longitudinal comparisons across materially different hardware.

---

# 16. Operator Home Screen

The daily UX could be very compact:

```text
SCYTHE / SENSOR OPERATIONS

READY
XTR-01       Antenna       ● Ready
Remote-07    SCOS          ● Ready

LIMITED
RTL-02       Bench         ◐ Calibration stale

OFFLINE
XTR-OLD      Retired       ○ Offline


Attention
────────────────────────────────────────────
1 calibration approaching expiry
1 remote sensor position unverified
0 quarantined captures
3 unreviewed imported datasets


Recent observations
────────────────────────────────────────────
14:42  XTR-01  445.05 MHz      ACCEPTED
14:31  XTR-01  100.80 MHz      ACCEPTED
13:58  Remote  915 MHz         WARNING
```

This should be operationally useful without requiring a PhD in metadata schemas.

---

# 17. Expert / Forensic View

Advanced users can open the underlying evidence chain:

```text
Observation 0142

CHAIN
mission
  ↓
session
  ↓
observation_plan
  ↓
sensor_state_receipt
  ↓
capture
  ↓
capture_manifest
  ↓
analysis:fft-v4
  ↓
finding:feature-445050
```

Every node has a digest.

Clicking a digest exposes:

```text
artifact
schema version
created timestamp
producer
input digests
software revision
```

That is the audit view.

---

# 18. Disclosure Modes

The same observation should be exportable under different disclosure profiles.

### Internal

```text
exact sensor coordinates
serials
calibration
anchor details
operator IDs
```

### Research

```text
sensor pseudonym
approximate geography
calibration state
capture metadata
no exact site
```

### Public

```text
sensor class
region
frequency/sample metadata
evidence results
no precise vantage
```

### Partner / SCOS

```text
standards-compatible SigMF/NTIA metadata
subject to explicit disclosure policy
```

This turns privacy into a projection policy rather than an irreversible redaction step.

---

# 19. Proposed Data Object

The central object could be:

```json
{
  "schema": "scythe.sensor-state.v1",

  "sensor": {
    "id": "xtr-01",
    "definitionDigest": "sha512:..."
  },

  "rfPath": {
    "id": "antenna-direct",
    "digest": "sha256:..."
  },

  "calibration": {
    "artifactId": "cal:a14e",
    "status": "CURRENT"
  },

  "position": {
    "configuredId": "site-mukilteo-v3",
    "assessment": "MEASURED",
    "providers": [
      "GNSS",
      "RTT_ANCHOR_CONSISTENCY"
    ]
  },

  "clock": {
    "source": "GNSS",
    "status": "SYNCHRONIZED"
  },

  "diagnostics": {
    "overload": false
  },

  "software": {
    "revision": "..."
  },

  "capturedAt": "...",

  "digest": "sha256:..."
}
```

The exact coordinates can live in a protected subdocument rather than this commonly propagated object.

---

# 20. Product Workflow

The full lifecycle becomes:

```text
REGISTER SENSOR
        ↓
DEFINE HARDWARE / RF PATH
        ↓
CALIBRATE
        ↓
ESTABLISH POSITION + TIME EVIDENCE
        ↓
DECLARE MISSION
        ↓
SELECT SCIENTIFIC QUESTION
        ↓
SCYTHE DERIVES REQUIRED SENSOR QUALITY
        ↓
PREFLIGHT
        ↓
AUTHORITY / APPROVAL
        ↓
FREEZE SENSOR-STATE RECEIPT
        ↓
ACQUIRE
        ↓
VERIFY DIGESTS + SENSOR STATE
        ↓
CLASSIFY CAPTURE QUALITY
        ↓
CREATE OBSERVATION
        ↓
ANALYZE
        ↓
DERIVE FINDINGS
        ↓
CORRELATE IN HYPERGRAPH
        ↓
EXPORT / SHARE UNDER DISCLOSURE POLICY
```

That is the entire Sensor Trust experience in one chain.

---

# 21. Recommended MVP

The first release should deliberately avoid touching hardware control.

### MVP 1

Implement only:

```text
Sensor Registry
Sensor Definition
RF Path Definition
Calibration reference
Position evidence status
Sensor State Receipt
SigMF export
Evidence-chain viewer
```

Existing acquisitions continue exactly as they do today.

SCYTHE simply produces better provenance around them.

### MVP 2

Add:

```text
#624 RTT anchor provider
GNSS provider
capture eligibility rules
diagnostic warnings
```

### MVP 3

Add:

```text
SCOS capability discovery
remote read-only sensor status
SigMF import
```

### MVP 4

Only then consider:

```text
SCOS acquisition actions
remote hardware execution
calibration orchestration
mobile sensor workflows
```

Those actions must pass through SCYTHE governance rather than bypassing it.

---

# 22. UX Philosophy

The operator should feel like SCYTHE is constantly answering four questions:

**Can I trust this sensor for the claim I want to make?**

**What changed since the last observation?**

**What exactly did we measure versus infer?**

**Can another analyst reproduce or challenge this result?**

NTIA gives SCYTHE a standards-oriented vocabulary for the first two layers.

SCYTHE supplies the rest: authority, evidence lineage, inference discipline, investigation, disclosure, and forensic reproducibility.

The resulting product is less like an SDR dashboard and more like an **instrumented evidence laboratory**.

That is the UX I would build toward.

The strongest differentiator here is the **question-first capture planner**: the operator chooses the claim they are trying to support, and SCYTHE works backward to determine whether the available sensor state is sufficient. That turns calibration, position, and provenance from metadata paperwork into active experimental controls.