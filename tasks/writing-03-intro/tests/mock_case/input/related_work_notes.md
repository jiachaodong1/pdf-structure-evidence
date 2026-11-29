# Related work notes（按路线整理的公开事实，仅作本地测试材料）

Source: arXiv:2608.17550 的 Related Work 与 Table 1。以下按方法路线重组，不按时间罗列；转述只使用论文可核对的事实。

## Related Work

### Flat Markdown and layout-aware parsing pipelines

- LayoutLMv3 uses unified text and image masking for document AI, but its output target is layout-aware pretraining rather than a compilable full-page representation [@huang2022].
- olmOCR is a strong document-parsing systems that recover page content for downstream use, yet their primary outputs remain linearized text or Markdown-like surrogates [@pozmanski2025].
- These pipelines reduce engineering cost, but flattened tables, aligned equations, and chart internals lose their symbolic structure; the paper argues this is a representation limit, not only a perception limit.

### Structured code generation for isolated elements

- UniMERNet targets real-world mathematical expression recognition and outputs markup for formulas [@wang2024].
- LATTE improves LaTeX recognition for tables and formulas with iterative refinement [@jiang2025].
- TikZero synthesizes graphics programs from text-guided inputs [@belouadi2025].
- OneChart extracts chart structure with an auxiliary token [@chen2024].
- These methods produce code for isolated regions; they do not preserve page context, cross-references, or the coupling between text and multiple SAE types, which the paper calls "semantic orphans".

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

- CADP differs from flat pipelines by outputting contextual LATEX plus executable Python, and from element-level code generation by requiring full-page coupling and re-injection verification.
- CADP-Bench differs from prior benchmarks by evaluating whether the reconstructed page can be compiled back and compared with the source page.
