# CargoLens: demo walkthrough script

**Length:** about 15 minutes of demo plus 5 minutes of questions (optional parts and cuts are marked ✂).
**Audience:** supervisor or examiners; may include customs practitioners.
**Goal:** show that the system works, is explainable, has honest limits, and why it matters economically.

Every shipment ID below exists in the live app (test-split data never used in training).

---

## Before the session (day before and 30 minutes before)

| ✓ | Check |
|---|---|
| ☐ | **Your IP is still allowed.** Open https://34-232-83-89.sslip.io. If it won't load, your ISP changed your IP: run `curl https://checkip.amazonaws.com`, put the new IP in `infra/terraform/terraform.tfvars` (`allowed_cidrs`), then `terraform -chdir=infra/terraform apply`. **If presenting from another network, add its IP the day before.** |
| ☐ | **Presenting remotely:** share one browser window, not the whole screen. Read passwords and terminals before you start sharing. The demo opens only from your own network, so if your connection changes (hotspot, VPN), its IP must be allowed first; keep any VPN off. Have the local fallback or screenshots open. |
| ☐ | **Update the demo** to the latest `main`: `bash infra/redeploy.sh` (keeps data). |
| ☐ | **Reset the demo** so every shipment is "awaiting decision": `bash infra/reset-demo.sh` (this also issues new passwords). |
| ☐ | **Get the passwords:** `MSYS_NO_PATHCONV=1 aws ssm get-parameter --with-decryption --name /cargolens/demo_credentials --query Parameter.Value --output text` |
| ☐ | Browser at **100% zoom**, light theme (projects better), other tabs closed, notifications off. |
| ☐ | Open three tabs, all signed in: **officer** (main), **supervisor** (dashboard), **auditor** (audit trail). Use separate browser profiles or a private window for each, because the session cookie is per browser. |
| ☐ | Backup: the screenshots in `docs/figures/` plus app screenshots in a slide deck. If AWS is unreachable, run locally (see *Fallback* at the end). |
| ☐ | Have `docs/evaluation.md` Fig. 1 and Fig. 4 ready as slides for the closing. |

---

## 0. Opening (1 min)

> "When I examined cargo, I compared X-ray images with paperwork by eye, under time pressure, for
> containers selected mostly from manifest data. Scanning is getting easier; *deciding what to open*
> is still the bottleneck. CargoLens is a proof of concept that does that comparison automatically,
> explains every flag, and ranks the queue so officers spend their time on the cargo that matters.
> Everything you'll see is synthetic: fictional countries, traders and containers. The scans are
> simulated with real X-ray physics."

## 1. Sign-in and the risk queue (1.5 min), officer tab

- Show the **login page** briefly: "Private deployment on AWS; HTTPS only, and only from approved IP addresses."
- **Risk queue:** "600 arrivals, already scanned and analysed, ranked by risk."
  - Point at the KPI tiles: about 57 high-risk.
  - Point at a row: the risk ring, band, **"Why it ranks here"** column, weight vs scan.
- Filter **High**, then **Personal effects** in the regime dropdown, then reset. "Officers can slice the queue."

> "The question for every row is: should we spend an inspection on this container?"

## 2. Case A: physics and AI agree (2.5 min), **CL-003677** (ranked #1)

Open **CL-003677** (declared: gearboxes, 2 crates).

1. **Scan viewer:** the goods map labels each region. Point at the **consumer electronics loaded at the nose**
   (front wall) with the declared machinery behind them. "The colours aren't decoration: this map *is* the
   model's output. Each pixel classified."
2. Toggle **Goods map** off and on; zoom in once (**+**), then reset. "Officers can check the raw scan themselves."
3. **Reason cards:** hover **"Undeclared goods in the load"** (about 58% of the loaded area, at the nose,
   behind the declared goods) and the region lights up on the scan.
4. **Weight check panel:** "This one involves no AI at all. X-ray attenuation is proportional to mass, so
   the scan carries its own weight. Declared 2,800 kg; the scan says about 4,700 kg, **+68%**, far outside the
   ±6% normal error." Point at the green tolerance band.
5. Source badges: **Physics**, **AI model**, **Rules**. "Officers always know which part of the system is talking."

> "Two independent lines of evidence: physics and image analysis. That's what makes it #1."

## 3. Case B: your field pattern, repeated "personal" electronics (2.5 min), **CL-003862**

Open **CL-003862** (declared: personal and household effects).

1. Scan: household goods, with one column of electronics cartons. "On its own this looks like any honest
   move. A couple of laptops in your belongings is normal. That's exactly how this gets past officers."
2. Reason cards: **"Repeated personal-effects claims"** and **"Same goods again under personal relief"**.
   Read them out: about **4 electronics cartons**, and the importer has claimed relief **9 times in 12 months**.
3. **Who is shipping** panel: private importer, **relief claims (12 mo): 9** highlighted in red.

> "The scan alone can't catch this. What the system adds is memory across trips. This pattern came
> straight from my experience examining cargo."

✂ *Optional contrast:* **CL-003720** has a large block of identical electronics hidden among household
goods ("Commercial quantity in personal effects", with an estimated duty at stake).

## 4. Case C: paperwork contradicts itself (1.5 min), **CL-003882**

Open **CL-003882** (declared: refined cane sugar, entered under the raw-sugar code).

- Reason card **"Description does not match HS code"**: 35% vs 10% duty and the duty at stake.
- The scan looks perfectly normal. "This is pure paperwork fraud: wrong code, honest description."

✂ *Harder version:* **CL-003910** (declared "Parts of pumps"; really complete pumps) has **no warning
flags**, only a context note that the code is a common misclassification target, yet it is ranked #88
of 600 (medium band). Open the **Risk score breakdown**: "When the description is changed to match the
false code, nothing contradicts. The risk model still noticed: a commonly abused code, the duty gap and
the trader's history. Each bar is an exact contribution, and stronger evidence can never lower the score."

## 5. The officer decides; the system records (2 min)

Back on **CL-003677** (or **CL-003908**, ranked #3: a dense object of about 0.20 m², ~315 kg, hidden among
hand tools, plus an undervaluation flag):

1. Type a note: *"Agree, undeclared goods at nose. Request devanning."* Click **Inspect**.
2. The **simulated outcome** appears (clearly labelled *Simulated*), with revenue at stake or "seizure case".
3. Switch to the **auditor tab**, open **Audit trail**, and click **Verify chain integrity**: "Chain intact."
4. Point at your decision in the **Details** column: the note, plus the **model and score you saw** when you decided
   ("Model baseline · score 100 (high)").

> "Every view and every decision is written to a hash-chained log. If anyone edits a past decision,
> verification fails and shows where. The system recommends; the officer decides; the record can't be quietly changed."

## 6. Honesty: what it gets wrong (1.5 min)

- **False alarm:** **CL-003924** is an honest household move with about 7 electronics cartons, flagged because
  the importer has claimed relief 5 times. "That's why the officer decides. The flag says *look*, not *guilty*."
- **Miss:** **CL-003977** has a dense object concealed in personal effects, yet it ranks **428 of 600**: the
  scan model didn't see it. "Small, low-contrast concealment is the hardest case. On the harder stress-test
  data, concealment detection falls to about 60%."

> "I'd rather show you where it fails than pretend it doesn't."

## 7. Supervisor view and the economics (2 min), supervisor tab, then slides

1. **Dashboard:** targeting curve versus random; hit rate; revenue.
2. Switch to slides (**Fig. 1**, then **Fig. 4**):

> "At a realistic 2% irregularity rate, inspecting 5% of containers, CargoLens catches about **92%** of
> irregular shipments on held-out data, versus **31%** for trader/route targeting. On deliberately harder
> data the models never saw, that falls to **66%**, still nearly double. To catch 90%, it needs about
> **4%** of containers inspected versus **68%**."

> "The money figures in my evaluation use placeholder costs, not sourced agency figures, so treat them as
> illustrative. The detection results don't depend on them. The sensitivity analysis shows which inputs drive the
> economic conclusion: volume, irregularity rate and duty recovered, not inspection cost."

## 8. ✂ Secure delivery (1.5 min, optional), browser tab with the README

Open the repository README at **Secure delivery on EKS** and point at the diagram. Nothing is running: the cluster is
created for a session and destroyed afterwards, so this part is recorded evidence and not a live demo.

1. "Every change is tested, scanned and signed. The cluster admits only images that carry this repository's signature."
2. "A new risk model is treated with the same suspicion as new code. Before officers see it, a gate compares it with a
   fixed baseline. Only then does it get 25%, then 50%, then all of the traffic, and it's pulled back if it misbehaves."
3. Point at the results table: "I tested it with a deliberately weak model. The gate rejected it **29 seconds** after the push
   and no officer ever saw it. A good one reached everyone in about 11 minutes with no failed requests. One I broke on purpose
   was pulled back in about **80 seconds**; 10 requests failed, with an error rather than a hidden shipment."
4. *Optional:* the audit page screenshot with the verdicts (the filter **Risk model verdicts only**). The live demo serves the
   baseline, which has no gate verdicts, so there the filter says "No risk model has been evaluated yet".

> "So accountability covers the models as well as the officers: which model was approved, on what figures, and which one
> was behind each decision."

Honest limits: the gate uses synthetic ground truth, which a real authority wouldn't have; its figures are operational checks and
not dissertation results; and the screenshot comes from a local run, not from the EKS session.

## 9. Close (30 s)

> "Three things: it works end to end on realistic synthetic data; it explains itself, and the explanations
> are checkable; and its value is economic as much as technical: fewer, better inspections. Next step: validation on real scans and declarations."

---

## Likely questions and answers

| Question | Answer (with evidence) |
|---|---|
| *Synthetic data: why should we believe any of it?* | Real cargo scans are restricted. The physics is real (Beer-Lambert, noise, saturation, calibration drift). Results are presented as an **upper bound**, with a **stress test without retraining** as the conservative anchor (92% → 66%). Precedent: threat image projection for training detectors (Rogers et al. 2016). |
| *Isn't the AI a black box?* | No single black box. The goods map *is* the prediction; the weight check is pure physics; rules are readable; the risk score has exact SHAP factors with monotone constraints (Rudin 2019; Lundberg et al. 2020). |
| *What does it miss?* | Small low-contrast concealments; weight fraud on noisy scanners (~60% under stress); misclassification with a matching description (invisible to imaging; caught only via context). Imaging complements intelligence and audit; it doesn't replace them. |
| *Why not just scan everything?* | Scanning everything doesn't tell you what to open (GAO 2009; Bakshi et al. 2011). CargoLens is the decision layer for "scan all, open few". |
| *Could smugglers game it?* | Yes, adaptively. The synthetic smugglers don't adapt (a stated limitation; Wein et al. 2006). Mitigations: officer feedback loop, periodic retraining, mixing in exploratory inspections (Kim et al. 2023). |
| *Bias against countries or traders?* | Countries and traders are fictional by design (D-003). In real use: monitor flag rates by origin, audit the factors, keep humans deciding. |
| *How much would it cost?* | The PoC runs for about $21/month. Production cost is a placeholder ($120k/yr) in the model; the advantage only disappears above about $33M/yr under the current (placeholder) assumptions. The detection figures involve no costs. |
| *Is it secure?* | Private VPC, IP-restricted HTTPS, no SSH, encrypted storage, secrets in SSM, least-privilege role, CSRF/CSP/HSTS, throttled and audited logins, tamper-evident decision log (security.md). Not yet independently penetration-tested. |
| *How do you know a new model isn't worse?* | It must pass a gate against a fixed baseline (AUC, detection at 20% inspected, overlap, share rated high) before any officer sees it, then earn traffic in steps. A weak test model was rejected: AUC 0.740 against 0.985 (deployment.md, 29 Nov 2026). With real data the gate would use inspection outcomes, which are delayed and biased. |
| *Why Kubernetes for a small app?* | It isn't needed for the demo, which runs on one small server. It shows signed-image enforcement and gradual model releases on a platform shared with another app; created per session and destroyed afterwards. |
| *What does "virtualised surveillance" mean here?* | The inspection decision moves into software: scans and declarations are analysed centrally in the cloud and reviewed remotely, and only the shortlisted containers are physically opened. |
| *What's next?* | Real-data pilot on historical scans; sourced cost figures; dual-energy material discrimination; text-model HS classification; a passenger-baggage module reusing the repeat-relief logic. |

---

## Fallback: run it locally if AWS is unreachable

```bash
# on your laptop (Docker running), from the project folder
docker build -t cargolens-api:local .
cd deploy && docker compose --env-file .env.local up -d
MSYS_NO_PATHCONV=1 docker compose --env-file .env.local exec api python -m cargolens.api.loader /bundle --reset --credentials-out /srv/app/creds.txt
MSYS_NO_PATHCONV=1 docker compose --env-file .env.local exec api cat /srv/app/creds.txt
# open http://localhost
```
(`deploy/.env.local` must exist; it was created during Phase 4 testing.) Last resort: the screenshots in the slide deck.

## Timing cheat-sheet

| Segment | Minutes | Cumulative |
|---|---|---|
| Opening | 1 | 1 |
| Queue | 1.5 | 2.5 |
| CL-003677 physics + AI | 2.5 | 5 |
| CL-003862 repeated personal relief | 2.5 | 7.5 |
| CL-003882 HS misclassification | 1.5 | 9 |
| Decide + audit | 2 | 11 |
| Honest limits | 1.5 | 12.5 |
| Dashboard + economics | 2 | 14.5 |
| Close | 0.5 | 15 |

✂ **With secure delivery (section 8):** add 1.5 minutes, or make room by skipping section 4.

✂ **10-minute version:** skip sections 4 and 8 and the optional contrasts, and shorten section 6 to one sentence.
