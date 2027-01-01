# Public evidence and design assumptions

Source review on 1 January 2027. Supplier pages describe their own products and roadmaps. None is a procurement agreement with X288.

| Ref | First-party reference | Evidence used and limit |
| --- | --- | --- |
| 01 | [TSMC · 2 nm technology](https://www.tsmc.com/english/dedicatedFoundry/technology/logic/l_2nm) | N2 uses nanosheet transistors and entered volume production in Q4 2025. X288 has no design kit, tape-out agreement or frequency result. |
| 02 | [TSMC · North America Technology Symposium](https://pr.tsmc.com/english/news/3302) | The 14-reticle CoWoS roadmap discusses about 20 memory stacks in 2028. The architecture and mechanical reservations here are independent proposals. |
| 03 | [Samsung · HBM4E sample announcement](https://news.samsung.com/global/samsung-electronics-begins-shipment-of-industry-first-hbm4e-samples) | Twelve-high 48 GB sample, 14 Gb/s design scenario and planned 16-high 64 GB density. This announcement distinguishes the DRAM process from the logic base. It does not confirm the planned stack at the assumed speed. |
| 04 | [SK hynix · HBM4E production announcement](https://news.skhynix.com/en/mass-production-hbm4e/) | The production announcement covers 8-high 32 GB. It describes 12-high 48 GB sampling separately. |
| 05 | [Micron · HBM4](https://www.micron.com/products/memory/hbm/hbm4) | A 36 GB HBM4 stack and 2,048 data lines provide a comparison. The 10 Gb/s scenario is a design input. |
| 06 | [AMD · Instinct MI400 family](https://www.amd.com/en/products/accelerators/instinct/mi400.html) | The MI455X is a product precedent for 12 stacks and 432 GB. Its published 23.3 TB/s does not predict X288 performance. |
| 07 | [Cadence · HBM4E PHY](https://www.cadence.com/en_US/home/tools/silicon-solutions/design-ip/memory-interface-and-storage-ip/hbm-phy/hbm4e.html) | A documented example has 32 channels and 2,048 bits at up to 12.8 Gb/s. That particular limit is below the study's 14 Gb/s target. This IP is not selected. |
| 08 | [X288 · P06 files at v2.5.0](https://github.com/LuxuriantTech/X288/tree/v2.5.0/hardware/p06) | Source of the original board outline, package reservation, component origins and open electrical constraints. |
| 09 | [X288 · v2.5.0 software evidence](https://github.com/LuxuriantTech/X288/tree/v2.5.0/release25) | An RTX 4070 Ti ran the software study. These measurements motivate design choices but cannot qualify hardware. |
| 10 | [X288 · validated Qwen3 model profile](https://github.com/LuxuriantTech/X288/tree/v2.5.0/model) | Model dimensions for the local memory arithmetic. The 405B-like model is a separate illustrative workload. |

The selected design range stops at the documented 20-stack example and a conditional 64 GB per stack. It is not a physical limit on all possible GPUs. The study does not rely on an orderable HBM5 or HBM6 part. A denser part should enter the baseline only with a capacity specification, interface and speed table, mechanical drawing, compatible PHY and supply commitment.

The supplied [physical design record](Physical-design.md) lists which quantities are placeholders. [Memory calculations](../model/README.md) distinguish nominal GB, binary test addresses and reserved capacity. All clock points, power scenarios, defect probabilities, lane counts inside the proposed processor, dimensions and mesh rates are engineering assumptions unless tied explicitly to one of the source rows above.

