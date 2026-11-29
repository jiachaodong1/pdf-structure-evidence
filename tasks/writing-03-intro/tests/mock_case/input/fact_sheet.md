# Fact sheet（由公开论文正文整理，仅作本地测试材料）

Source: arXiv:2608.17550. 下列为事实摘要，不是论文原文的完整复制；数字均保留论文报告值。

## Problem and motivation

- Scientific pages interleave continuous text with Structured Academic Elements (SAEs): tables, formulas, charts, and pseudocode.
- Markdown is the most common machine-actionable surrogate for PDF pages, but it has three limitations: structural collapse for merged tables and aligned equations; chart opacity because charts become raster crops without data or rendering logic; and non-verifiability because flat text cannot be recompiled and compared with the source page.
- Existing document-parsing benchmarks are either Markdown-based or evaluate isolated elements, so they do not test whether a full page can be recompiled and verified.

## Method

- CADP reconstructs a full page as contextual LATEX plus executable Python.
- Generated code is re-injected into the original document environment, compiled, rendered, and visually compared with the source page.
- CADP-Bench contains 1,630 expert-verified full academic pages; each page couples main text with at least two SAE types.
- Evaluation follows a re-injection compilation protocol with code metrics (Exec. Rate, TEDS, PRS, Reading Order) and visual metrics (PageIoU, CDM, VRF, Pixel Sim.).

## Results

- Frontier MLLMs still struggle to produce high-fidelity executable reconstructions.
- On pseudocode, Gemini-3-Pro reaches 56.52 VRF-S, while GPT-5.4 reaches 13.04 and Claude Opus 4.6 reaches 17.39.
- An exploratory multi-agent system improves over the static base model by roughly 3 to 7 points across dimensions, but some modules have counter-productive effects on formulas or pseudocode.
- Removing visual feedback increases the formula score from 74.20 to 75.30; removing multi-agent collaboration raises pseudocode from 61.80 to 62.50.
- A case study reports VRF-A scores of Layout 75.00, Table 58.33, Chart 43.75, and Pseudocode 100.

## Limitations and scope

- The benchmark covers full academic pages and SAE types represented in its source corpus; it does not establish coverage for arbitrary scientific genres or non-English pages.
- Visual metrics depend on an MLLM-as-a-judge protocol, which can misread dense small symbols.
- The multi-agent baseline is exploratory, not a claim that agentic scaffolding solves the task.
