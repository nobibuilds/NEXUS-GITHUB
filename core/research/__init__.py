"""core/research — automatic web research for NEXUS.

    router     decides how much research a request needs: QUICK (answer directly),
               LIVE (search and read sources now) or DEEP (a background research task)
    providers  search providers behind one interface, with caching, retries,
               timeouts, query reformulation and de-duplication
    quality    source credibility, publication dates and freshness, contradiction
               detection and canonical URLs
    live       the in-conversation LIVE research path: search, open the original
               pages, extract evidence passages, cite them
    export     Markdown reports to DOCX and PDF

Everything fetched from the web is untrusted data (core/outcome.untrusted). Nothing
in this package can reach memory, files outside its own task folder or desktop
tools: research agents get web tools only (core/tasks/tools.py).

Adapted in part from Mark LVIII (FatihMakes, CC BY-NC 4.0): the staged research
runner in core/tasks/research.py and the page reader in core/tasks/web.py come
from upstream. The modules in this package are NEXUS additions. See
UPSTREAM_TRACKING.md.
"""
