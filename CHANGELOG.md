# Changelog

## 0.2.0 — 2026-12-27

Complete rewrite as a local-first AI office workbench.

- New unified local web application (`python -m officeai`) with one shared model configuration.
- **SlideLoom**: Markdown outline / AI-authored structured decks, four designed themes, eight slide layouts, standalone HTML presentation and native editable PPTX export with speaker notes.
- **DocAtlas**: PDF/DOCX/PPTX/XLSX/text/markdown/HTML ingestion, section-aware chunking, Chinese-aware BM25 retrieval, grounded chat with citations and extractive fallback.
- **DataPrism**: CSV/XLSX profiling, deterministic insights, one-click suggested analyses, structured NL-to-plan analysis, and dependency-free SVG charts.
- OpenAI-compatible provider support (DeepSeek, OpenAI, Ollama, vLLM, OpenRouter, …) with env fallback and connection test.
- 33 stdlib unittest tests including an HTTP keep-alive regression test and a headless-Chrome UI smoke flow.
