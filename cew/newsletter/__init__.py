"""Turn an edition into a newsletter draft.

`config` reads `newsletter.toml`; `select` picks and formats each
audience's entries; `openrouter` talks to free AI models; `writer` asks
them for short paragraphs and rejects any that invent numbers; `render`
assembles the Markdown draft.
"""
