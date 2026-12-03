# §5.21 where the antenna-on power sits, and venue-matched controls (2026-12-02)

Evidence record and results. It changes no frozen file, test or behaviour: two new analysis scripts read the dataset mirror and the persistence detection documents and change none of them. The evidence class stays observation-only; no catalogue entry, classification or origin claim.
Dataset revision `3f43bca11139f069715b7200b9623660652984cf` (mirror on dedirock verified: 3,880 files, 0 mismatches, 0 missing); persistence code unchanged (hash `072920aa...`).

## 1. Excess spectrum: antenna-on minus load-fitted, per tuning (`excess_spectrum.py`)
Each antenna-on window is reduced to its settled part (the rule of `detect --settled`), its 4096-bin power spectrum is placed on the absolute frequency axis, and the load-fitted capture of the same tuning at the same venue (nearest centre) is subtracted on the common axis (gain 29.0 dB in both, so the levels are comparable). Per visit: median excess over the eligible bins (the broadband level), 90th percentile, share of bins over 6 dB, narrow lines (at least 10 dB over the load, at most 6 kHz wide) and a 256-bin profile. Results: `excess_spectrum_muk11817_20261202_rev3f43bca1.json`, `excess_spectrum_alderwood19401_20261202_rev3f43bca1.json`.

**11817 Harbour Pointe Blvd** (run `run_20261202_muk11817`, load `muk11817_load_20261202`, healthy receiver): a broadband raise of the floor, not lines.
- Median excess +8.7 dB (lower band, 111 visits) and +5.3 dB (upper band, 81); it falls with frequency (correlation -0.81): about +11 dB at 401-404 MHz, +9 to +10 dB at 417-425 MHz and +5 dB above 445 MHz.
- Flat within a visit (profile spread 1.75 dB median); 40 of 192 visits have any narrow line over the load and none has more than 8.
- The gate follows it: of 75 visits with an excess of 8 dB or more, none passed; of 26 visits under 5 dB, 20 passed. The gate-failed visits sit at +8.2 dB median, the passing at +5.2 dB.

**19401 Alderwood Mall Pkwy** (run `run_20261201_alderwood19401`, load `lynn19401_load_20261201`, whose own floor is raised +1.24/+3.16 dB): smaller and uneven.
- Median excess +4.3 dB (lower) and +3.7 dB (upper), measured against a load set that is itself raised, so it understates the excess over a normal receiver; correlation with frequency -0.29.
- A few visits are far higher: +20.3 dB median at 414.0 MHz, and a 90th percentile of +26 dB at 462.9 MHz where 40.6% of samples clipped. The 60 clipped visits have the same median excess as the unclipped ones (+4.0 against +4.1 dB), so the clipping comes from short strong episodes, not a steady raise.
- Of 10 visits with an excess of 8 dB or more, none passed; of 144 under 5 dB, 76 passed. 10 windows were too short once settled. 61 of 192 visits have a narrow line over the load.

What it does not show: what produces the 11817 floor raise or the 19401 episodes. A broadband source and many strong carriers are not separated by these data.

## 2. Venue-matched controls (`venue_controls.py`)
The persistence pass pools all 18 load-fitted sets when it assigns a control state. Here each run that detects a persistent frequency is paired only with the load-fitted sets of the same `site_key`, using the pass's own rule (`control_state`: at least 3 observing captures, present at 60%, absent at 80%). Results: `venue_controls_20261202_rev3f43bca1.json`.
- 63 persistent frequencies: **2 present at a matched venue** (403.200 MHz at 12502 Mukilteo Speedway, 19401 and 11817; 444.2885 MHz at 12426 Mukilteo Speedway and 11817), **7 absent at every matched venue** (401.238, 426.002, 445.0495, 445.055, 450.002, 450.026 and 450.061 MHz), **6 absent where a matched control exists and untested elsewhere**, and **48 with no usable matched control**.
- No matched control exists for Harbour Pointe, 6th Ave, 4323 196th St SW and 18606 Alderwood Mall Pkwy; the other venues' matched sets often observe too few captures at the line's frequency.
- Six frequencies the pooled rule calls load present (411.392, 417.600, 422.400, 446.400, 452.608 and 464.896 MHz) have no usable matched control: this does not contradict them, the same-venue load sets mostly do not observe them.
- At Highway 99 (16 captures per frequency) and 12426 Mukilteo Speedway the lines near 445 and 450 MHz are absent with the load, which narrows the leakage caveat for those venues only.

## Limits
- The excess uses one load capture per tuning (nearest centre); at 11817 and 19401 the 56 non-standard tunings have a single capture at retune offset 0, so the excess for those includes any load-capture noise.
- The 19401 baseline is raised, so its excess is relative to a raised floor.
- Venue-matching is rarely testable with the present load sets (48 of 63).
- Eight unit tests (`test_excess_and_matched.py`) cover the axis alignment, the line counting and the matched-state logic on synthetic spectra.
