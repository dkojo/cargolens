# Annotated bibliography

Sources found and checked by web search on 27 Nov 2026. **Verified** = bibliographic details
(authors, title, venue, year) were confirmed against a publisher, repository or index page.
Summaries come from abstracts and official pages; where I could not read the full text, it says
so. **Read each source yourself before citing its findings.** Nothing here was cited from memory
without a check.

Format below is Harvard-style; convert to your department's style.

---

## A. Border management, customs risk management and trade facilitation

**McLinden, G., Fanta, E., Widdowson, D. and Doyle, T. (eds.) (2011)** *Border Management Modernization*. Washington, DC: World Bank. ISBN 978-0-8213-8596-8. Open access (CC BY 3.0 IGO). <https://openknowledge.worldbank.org/handle/10986/2544>. *Verified.*
- A "whole of government" view of border management, with chapters on risk-based compliance, ICT, single windows and the private sector.
- **Use in:** Ch. 1 (context), Ch. 2.1 (risk management as the organising principle of modern border agencies).

**Laporte, B. (2011)** 'Risk management systems: using data mining in developing countries' customs administrations', *World Customs Journal*, 5(1), pp. 17–28. DOI 10.55596/001c.92448. Open access. <https://www.worldcustomsjournal.org/article/92448-risk-management-systems-using-data-mining-in-developing-countries-customs-administrations>. *Verified* (one secondary record gives pp. 17–27).
- Statistical scoring can predict declarations with infractions and replace selectivity rules that "produce many controls and few recorded infractions". A related FERDI working paper on Senegal is titled *Inspecting less to inspect better* (2012).
- **Use in:** Ch. 2.4; Ch. 6. The idea of inspecting less to inspect better is exactly what Fig. 1 and §3 of the evaluation quantify.

**World Customs Organization (2021)** *SAFE Framework of Standards to Secure and Facilitate Global Trade*, 2021 edition. Brussels: WCO. Endorsement note: <https://www.wcoomd.org/en/media/newsroom/2021/april/the-safe-working-group-endorses-the-safe-2021-framework.aspx>. *Edition and endorsement verified; I did not read the 2021 text itself.*
- Also relevant: WCO *Customs Risk Management Compendium*, which describes risk management as underpinning all modern customs administration, and risk-based use of non-intrusive inspection (NII) to make inspection more effective and reduce delays.
- **Use in:** Ch. 2.1. Quote the 2021 wording only after checking the official PDF.

**Hummels, D.L. and Schaur, G. (2013)** 'Time as a trade barrier', *American Economic Review*, 103(7), pp. 2935–2959. NBER WP 17758. <https://www.nber.org/papers/w17758>. *Verified.*
- Each day in transit is worth an ad valorem tariff of **0.6–2.1%** of the goods' value (AER version; the working paper says 0.6–2.3%).
- **Use in:** Ch. 2.6 and Ch. 5. This is a principled way to replace the `trader_delay_usd` placeholder: delay cost ≈ days held × 0.6–2.1% × shipment value.

## B. Non-intrusive inspection, 100% scanning and inspection operations

**US Government Accountability Office (2009)** *Supply Chain Security: Feasibility and Cost-Benefit Analysis Would Assist DHS and Congress in Assessing and Implementing the Requirement to Scan 100 Percent of U.S.-Bound Containers* (GAO-10-12). <https://www.gao.gov/products/gao-10-12>. *Verified.*
- Finds the feasibility of 100% scanning unproven, with no cost-benefit analysis covering costs borne outside the US. The recommendations are recorded as "Closed – Not Implemented".
- **Use in:** Ch. 1 and Ch. 2.2. It shows the policy gap this dissertation addresses: scanning everything is not enough without a way to decide *what to look at*.

**Bakshi, N., Flynn, S.E. and Gans, N. (2011)** 'Estimating the operational impact of container inspections at international ports', *Management Science*, 57(1), pp. 1–20. DOI 10.1287/mnsc.1100.1252. *Verified.*
- Simulation with terminal data: only a small share of load can be fully inspected, but a **fast primary scan of everything plus slow secondary inspection of the few that fail** is feasible.
- **Use in:** Ch. 2.2 and Ch. 6. CargoLens is a decision layer for that screening model: scan all, analyse all virtually, open few.

**Wein, L.M., Wilkins, A.H., Baveja, M. and Flynn, S.E. (2006)** 'Preventing the importation of illicit nuclear materials in shipping containers', *Risk Analysis*, 26(5), pp. 1377–1393. DOI 10.1111/j.1539-6924.2006.00817.x. *Verified.*
- An optimisation model of layered container security under congestion and budget limits, treating adversaries as adaptive (game-theoretic). Full text not checked.
- **Use in:** Ch. 2.2 (inspection as constrained optimisation; adaptive adversaries) and Ch. 6 (limitation: synthetic smugglers here do not adapt).

## C. Automated analysis of cargo X-ray images

**Rogers, T.W., Jaccard, N., Morton, E.J. and Griffin, L.D. (2017)** 'Automated X-ray image analysis for cargo security: critical review and future promise', *Journal of X-Ray Science and Technology*, 25(1), pp. 33–56. arXiv:1608.01017. *Verified.*
- The key review: it splits the field into preprocessing (including threat image projection and material discrimination) and image understanding (**automated threat detection** and **automated contents verification**). It calls the field immature and lists research gaps.
- **Use in:** Ch. 2.3. CargoLens's scan-vs-declaration comparison is *automated contents verification* in the review's terms.

**Jaccard, N., Rogers, T.W., Morton, E.J. and Griffin, L.D. (2017)** 'Detection of concealed cars in complex cargo X-ray imagery using deep learning', *Journal of X-Ray Science and Technology*, 25(3), pp. 323–339. DOI 10.3233/XST-16199. arXiv:1606.08078. *Verified.*
- CNNs detect cars hidden in cargo (export fraud, tax evasion). Notes that cargo scanners are routinely used to check conformity with the manifest.
- **Use in:** Ch. 2.3 (deep learning on real cargo X-ray works) and Ch. 3 (justifies a CNN-family model).

**Rogers, T.W., Jaccard, N., Protonotarios, E.D., Ollier, J., Morton, E.J. and Griffin, L.D. (2016)** 'Threat Image Projection (TIP) into X-ray images of cargo containers for training humans and machines', *Proc. IEEE International Carnahan Conference on Security Technology (ICCST)*, Orlando, pp. 1–7. *Verified* (abstract only).
- Projects threat items into real cargo scans, varying position, magnification, noise, density and obscuration, to train people and machine-learning detectors.
- **Use in:** Ch. 3. This is precedent for synthetic or projected training data. The planted anomalies here (dense blocks, packets, false walls) follow the same logic.

**Tuszynski, J., Briggs, J.T. and Kaufhold, J. (2013)** 'A method for automatic manifest verification of container cargo using radiography images', pp. 339–356, Springer (December 2013). ProQuest record: <https://www.proquest.com/docview/1441227798>. *Authors, title, pages and date verified; **journal name not confirmed** (likely* Journal of Transportation Security*; check before citing).*
- Learns the typical radiographic appearance of cargo types and checks new scans of a declared type against it, using real stream-of-commerce scans labelled with manifests.
- **Use in:** Ch. 2.3. The **closest prior work** to CargoLens; contrast it with this project's per-pixel goods map, physics weight check, rules and economic evaluation.
- A later Optical Engineering (SPIE) paper from the same author applies DeepLab v3+ segmentation to cargo X-ray for manifest verification (abstract seen on the SPIE profile; title not confirmed). Locate it via the SPIE Digital Library.

**Ronneberger, O., Fischer, P. and Brox, T. (2015)** 'U-Net: convolutional networks for biomedical image segmentation', *MICCAI 2015*, LNCS 9351, pp. 234–241. arXiv:1505.04597. *Verified.*
- **Use in:** Ch. 3 and Ch. 4 (scan model architecture).

## D. Data-driven customs fraud detection and HS classification

**Kim, S., Tsai, Y.-C., Singh, K., Choi, Y., Ibok, E., Li, C.-T. and Cha, M. (2020)** 'DATE: Dual attentive tree-aware embedding for customs fraud detection', *Proc. 26th ACM SIGKDD Conference on Knowledge Discovery & Data Mining* (Applied Data Science track, virtual event, Aug. 2020). DOI 10.1145/3394486.3403339. *Verified* (page numbers not checked; take them from the DOI page).
- Ranks declarations by fraud likelihood *and expected revenue*, combining tree models (interpretability) with attention. Adopted in the WCO BACUDA project.
- **Use in:** Ch. 2.4 and Ch. 6. The state of the art in declaration-only targeting. CargoLens adds the image evidence that declaration-only models cannot see; compare with the "trader/route targeting" baseline.

**Kim, S., Mai, T.-D., Han, S., Park, S., Khanh, T.N.D., So, J., Singh, K. and Cha, M. (2023)** 'Active learning for human-in-the-loop customs inspection', *IEEE Transactions on Knowledge and Data Engineering*, 35(12), pp. 12039–12052. DOI 10.1109/TKDE.2022.3144299. *Verified.*
- Inspecting only the "most likely" items maximises short-term revenue but stops the model learning. Mixing in uncertain items does better over time. Uses real trade logs from three African countries.
- **Use in:** Ch. 6 and Ch. 7 (future work: the feedback loop from officer decisions in CargoLens could use this exploration strategy).

**HS classification with machine learning:** several recent works (Korea Customs Service explainable HS recommender; a Dutch customs model scoring the correctness of HS codes, about 71% accuracy; BERT-based approaches). They show that *text-based* misclassification detection is an active area. Pick one or two and verify individually, starting from:
- <https://repository.tudelft.nl/record/uuid:9f440bb8-06c3-4636-aa74-8c284f89bdeb> (machine learning to identify the correctness of HS codes in import declarations)
- <https://ar5iv.labs.arxiv.org/html/2111.01663> (Korea Customs, pre-trained language models for HS headings)
- **Use in:** Ch. 2.4 and Ch. 6. CargoLens's keyword rule catches honest-description misclassification. A trained text model like these is the natural upgrade.

## E. Explainability, accountability and rights

**Rudin, C. (2019)** 'Stop explaining black box machine learning models for high stakes decisions and use interpretable models instead', *Nature Machine Intelligence*, 1(5), pp. 206–215. DOI 10.1038/s42256-019-0048-x. *Verified.*
- Post-hoc explanations of black boxes can be unreliable or misleading, so use inherently interpretable models for high-stakes decisions.
- **Use in:** Ch. 2.5, Ch. 3 and Ch. 4. It justifies D-011 (segmentation *is* the explanation), the separation of physics and rules from ML, and the monotone constraints.

**Lundberg, S.M. and Lee, S.-I. (2017)** 'A unified approach to interpreting model predictions', *Advances in Neural Information Processing Systems 30 (NIPS 2017)*. arXiv:1705.07874. *Verified.*

**Lundberg, S.M., Erion, G., Chen, H., DeGrave, A., Prutkin, J.M., Nair, B., Katz, R., Himmelfarb, J., Bansal, N. and Lee, S.-I. (2020)** 'From local explanations to global understanding with explainable AI for trees', *Nature Machine Intelligence*, 2(1), pp. 56–67. DOI 10.1038/s42256-019-0138-9. *Verified.*
- TreeSHAP: exact Shapley explanations for tree models, which is what the risk breakdown uses.
- **Use in:** Ch. 3 and Ch. 4 (risk factor explanations are exact, not approximate).

**Chen, T. and Guestrin, C. (2016)** 'XGBoost: a scalable tree boosting system', *Proc. 22nd ACM SIGKDD*, pp. 785–794. DOI 10.1145/2939672.2939785. *Verified.*

**Molnar, P. (2020)** *Technological Testing Grounds: Migration Management Experiments and Reflections from the Ground Up*. EDRi and Refugee Law Lab. <https://edri.org/our-work/technological-testing-grounds-border-tech-is-experimenting-with-peoples-lives/>. *Verified* (read via summaries, not the full PDF).
- Warns that automated border technologies can be arbitrary, discriminatory and unaccountable. Recommends human rights impact assessments and oversight.
- **Use in:** Ch. 2.5 and Ch. 6 (governance). This project targets goods, not people, but the same accountability demands apply: human in the loop, audit trail, fictional rather than real countries (D-003).

## F. Research method

**Hevner, A.R., March, S.T., Park, J. and Ram, S. (2004)** 'Design science in information systems research', *MIS Quarterly*, 28(1), pp. 75–105. DOI 10.2307/25148625. *Verified.*

**Peffers, K., Tuunanen, T., Rothenberger, M.A. and Chatterjee, S. (2007)** 'A design science research methodology for information systems research', *Journal of Management Information Systems*, 24(3), pp. 45–77. DOI 10.2753/MIS0742-1222240302. *Verified* (Winter 2007–8 issue; some citations say 2008).
- **Use in:** Ch. 3. The dissertation builds and evaluates an artefact. Peffers's six steps (problem → objectives → design → demonstration → evaluation → communication) map onto Phases 1–5 of this project.

---

## Gaps to fill yourself

- **Your own agency's or region's figures:** inspection costs, scanning volumes, irregularity rates, duty recovered. These turn the placeholder economics into findings.
- **A source on officer image-interpretation time** (to replace `review_min_manual` / `review_min_assisted`).
- **Literature on "virtualised" or remote image analysis** (centralised image-analysis centres reviewing scans from several sites). This matches your title well; search for "remote image analysis centre customs" or "centralised NII image analysis".
