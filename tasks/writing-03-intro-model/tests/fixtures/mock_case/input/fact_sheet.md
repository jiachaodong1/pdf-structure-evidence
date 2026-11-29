# Fact sheet（合成 mock，仅作本地测试材料）

> PageCode 为虚构论文；下列事实与数字均为测试用合成值，不是真实论文结果，也不是平台案例。

## Problem and motivation

- Scientific pages interleave running text with structured academic elements (SAEs): tables, formulas, charts, and pseudocode.
- Markdown is a common machine-actionable surrogate for PDF pages, but it has three representation limits: structural collapse for merged tables and aligned equations; chart opacity because charts become raster crops without data or rendering logic; and non-verifiability because flat text cannot be recompiled and compared with the source page.
- Existing document parsing benchmarks are either Markdown-based or evaluate isolated elements, so they do not test whether a full page can be recompiled and verified.

## Method

- PageCode reconstructs a full page as contextual LaTeX plus executable Python.
- Generated code is re-injected into the original document environment, compiled, rendered, and visually compared with the source page.
- PageCode-Bench is a synthetic benchmark of 1,200 full pages; each page couples running text with at least two SAE types.
- Evaluation follows a re-injection compilation protocol with code metrics (Exec. Rate, TEDS, PRS, Reading Order) and visual metrics (PageIoU, CDM, VRF, Pixel Sim.).

## Results

- The three MLLM baselines still struggle to produce high-fidelity executable reconstructions.
- On pseudocode, Baseline-A reaches 56.0 VRF-S, while Baseline-B reaches 13.2 and Baseline-C reaches 17.5.
- An exploratory multi-agent system improves over the strongest static baseline by roughly 2 to 6 points across dimensions, but some modules have counter-productive effects on formulas or pseudocode.
- Removing visual feedback raises the formula score from 71.4 to 72.8; removing multi-agent collaboration raises pseudocode from 60.9 to 61.7.
- A case study reports VRF-A scores of Layout 74.0, Table 57.5, Chart 42.0, and Pseudocode 100.

## Limitations and scope

- The benchmark covers full pages and SAE types represented in its synthetic source corpus; it does not establish coverage for arbitrary scientific genres or non-English pages.
- Visual metrics depend on an MLLM-as-a-judge protocol, which can misread dense small symbols.
- The multi-agent baseline is exploratory, not a claim that agentic scaffolding solves the task.
