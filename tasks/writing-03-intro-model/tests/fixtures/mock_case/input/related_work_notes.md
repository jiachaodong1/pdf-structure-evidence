# Related work notes（合成 mock，仅作本地测试材料）

> 按方法路线重组；文献条目为公开文献元数据，转述句为测试编写的合成文本，不代表原文完整结论。

## Related Work

### Flat Markdown and layout-aware parsing pipelines

- LayoutLMv3 uses unified text and image masking for document AI, but its output target is layout-aware pretraining rather than a compilable full-page representation [@huang2022].
- olmOCR recovers page content for downstream use with vision-language models, yet its primary output remains linearized text or a Markdown-like surrogate [@pozmanski2025].
- These pipelines reduce engineering cost, but flattened tables, aligned equations, and chart internals lose their symbolic structure; the paper argues this is a representation limit rather than only a perception limit.

### Structured code generation for isolated elements

- UniMERNet targets real-world mathematical expression recognition and outputs markup for formulas [@wang2024].
- LATTE improves LaTeX recognition for tables and formulas with iterative refinement [@jiang2025].
- TikZero synthesizes graphics programs from text-guided inputs [@belouadi2025].
- OneChart extracts chart structure with an auxiliary token [@chen2024].
- These methods produce code for isolated regions; they do not preserve page context, cross-references, or the coupling between running text and multiple SAE types.

### Benchmarks and evaluation

- TabLeX provides structure and content annotations for scientific tables [@desai2021].
- OmniDocBench benchmarks diverse PDF document parsing with comprehensive annotations [@ouyang2025].
- READoc is a unified benchmark for realistic document structured extraction [@li2025-3].
- ChartMimic evaluates chart-to-code generation [@yang2025].
- Existing benchmarks either target flat text extraction or isolated elements; none combines full-page context, multiple SAE types, and re-injection compilation.

### Surveys

- Recent surveys map multimodal document understanding and document parsing techniques [@ding2025; @zhang2024].
- They help organize the field but do not provide a verifiable full-page reconstruction protocol.

## Positioning

- PageCode differs from flat pipelines by outputting contextual LaTeX plus executable Python, and from element-level code generation by requiring full-page coupling and re-injection verification.
- PageCode-Bench differs from prior benchmarks by evaluating whether the reconstructed page can be compiled back and compared with the source page.
