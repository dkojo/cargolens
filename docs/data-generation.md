# Synthetic data: how it is made

Dataset `data/synthetic/v2`: **4,000 shipments**, seed `20261127`, generated in about 50 s.
v2 adds personal effects, HS misclassification and duty/revenue fields (DECISIONS D-016/D-017); see §7.
It is regenerated exactly from code and seed, so the data itself is never committed.

## 1. What a record contains

| Block | Contents | Who may read it |
|---|---|---|
| `scan` | 16-bit transmission image (128×512) + pixel label mask | models, UI (mask: evaluation only) |
| `declaration` | container ID (valid ISO 6346), route, shipper/consignee IDs, line items (HS code, description, packages, gross weight, customs value) | models, UI |
| `shipper`, `consignee` | years trading, AEO status, prior shipments / inspections / findings, usual goods | models, UI |
| `ground_truth` | irregularity type, plain-English explanation, true contents per section, true mass, concealment box, latent probability | **evaluation only** |

A test enforces that no ground-truth or latent field leaks into the model-facing blocks.

## 2. The scan physics

- The beam crosses the container's width. Each pixel records **areal density** *d* (g/cm²).
- Transmission follows Beer-Lambert: **T = exp(−μ·d)**, with μ ≈ 0.04 cm²/g, typical at 4–6 MeV.
- Realism added: photon noise (I₀ = 200,000 counts), detector-row gain streaks, saturation
  above about 305 g/cm², per-scan calibration drift (±4%) and a small material dependence.
- The container itself is modelled: corrugated walls, roof, timber floor and cross-members,
  front wall, doors with locking bars, and corner castings.
- Pixel ≈ 2.5 cm × 2.4 cm. Interior 480 × 98 px ≈ 12.03 m × 2.39 m (a 40 ft container).

**Scan-only weight estimate:** −ln(T)/μ, minus the known empty-container structure, integrated
over the interior. On clean loads: median error ≈ 0%, spread ≈ 6%. It reads low on very dense
cargo (saturation), and it reports that caveat.

## 3. Goods categories and their scan signatures

| Category | Signature in the scan | Typical 40 ft mass (median) |
|---|---|---|
| Textiles | compressed bales, soft fibrous texture, strapping bands | ~7.5 t |
| Electronics | light cartons with identical small dense components (repeating pattern) | ~4 t |
| Machinery | timber crates, sparse very dense metal parts with bores / shafts | ~8 t |
| Liquids | drums (darker centre, visible fill line) or IBC totes in cages | ~12 t |
| Foodstuffs | bags in brick pattern, pillow profile, granular | ~17 t |
| Furniture | mostly air, thin dense frames, cushions or shelves | ~3.4 t |
| Ceramic tiles | low, very heavy pallet stacks with striations | ~13 t |
| Tobacco | very regular master cases of uniform density | ~8 t |

## 4. Irregularities (20% of shipments; see D-006)

| Type | Share | What was planted | How it should be detectable |
|---|---|---|---|
| Misdeclared goods | ~5.5% | real goods differ from the declared goods, using economically motivated pairs (e.g. electronics declared as machinery or furniture, tobacco as textiles or food) | texture / structure does not fit the declared HS category |
| Under-declared weight | ~5% | declared weight is 55–85% of the true weight | physics weight estimate exceeds declared weight beyond tolerance |
| Concealment | ~6% | dense block (35%), organic packet cluster (45%) or false wall at the nose (20%) | local anomaly in the scan; heatmap should hit the stored box |
| Undeclared items | ~4% | an extra, undeclared goods section loaded at the nose | a second goods type in the scan; weight and package excess |

About 30% of irregular shipments are also **undervalued** (value × 0.4–0.7).

Honest shipments also contain realistic noise: weights estimated to ±3% and rounded, 5%
with small package-count errors, and 15% consolidated (two-line) loads. The system must not
flag these.

## 5. Trader and route context (see D-003, D-004)

- 12 fictional origin countries, 3 transshipment hubs, 400 shippers, 300 consignees.
- Each trader has a **hidden** risk propensity: most are near zero, and about 6% are high.
- The probability that a shipment is irregular depends on that propensity, the origin, the
  route, new-trader status and AEO certification (calibrated to the 20% target).
- The models only see observable proxies: prior inspections and findings are a noisy
  reflection of the hidden propensity.

## 6. Known limitations

- Single-energy model: there is no material discrimination (organic vs. metal) yet. A
  dual-energy extension is possible later.
- Side-view projection only (no second view angle), and 40 ft dry containers only.
- Textures are stylised. Real scans are messier, so performance here is an upper bound.
- Trader behaviour is static over the 91-day window (no adaptive smugglers).

## 7. v2 additions (from the project owner's field experience)

| Addition | Details |
|---|---|
| Personal effects & household goods | HS 9803.00 (fictional relief heading, 0% duty). Mixed, non-repeating scan signature: cartons of assorted contents, appliances with dense motors, odd furniture, rolled carpets. About 8% of shipments; consignee is a private importer (ID only, no invented names). 35% of honest moves include a few genuine personal electronics cartons. |
| Private importers | 260 individuals with a 12-month count of personal-effects claims. About 10% are abusers: they claim repeatedly and carry high hidden risk. |
| Irregularity: commercial goods in personal effects | **Large**: a block of identical electronics, tobacco or textile packages among household goods. **Small** (40%): a few electronics cartons, visually identical to an honest move; only the importer's claim history separates them. |
| Irregularity: HS misclassification | The goods are genuine, but entered under a lower-duty code from classic pairs (TVs → monitors, phones → phone parts, new → worn clothing, cigarettes → raw tobacco, refined → raw sugar, pumps → pump parts, seats → seat parts, floor tiles → other ceramics). 45% keep the honest description (code and description contradict); 55% change the description and value to match the false code. |
| Fictional tariff | Each HS line has a duty rate. Honest importers sometimes legitimately use the less common lines (genuine monitors, worn clothing...), so the code alone is never proof. |
| Revenue fields | Each record stores `true_duty_usd`, `declared_duty_usd` and `revenue_at_risk_usd`. Concealments are marked `prohibited_goods`. |

v2 test-split mix (600 shipments): clean 467, HS misclassification 29, concealment 29, misdeclared
26, under-declared weight 24, undeclared items 14, commercial goods in personal effects 11.
