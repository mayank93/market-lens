# Market Lens plan

The first release is a local research app for historical rolling returns. Start with Nifty 50, Nasdaq Composite, Nasdaq 100, S&P 500 and gold. Support other stocks and markets through the asset registry and imports.

1. Build provider adapters, data validation, local caching and refresh controls.
2. Implement arbitrary calendar horizons, independent entry and exit averaging, statistics and common-date comparison.
3. Add INR and USD conversion, inflation adjustment and explicit price versus total-return selection.
4. Build the interactive dashboard, reusable charts, distributions, heatmap, CSV export and reproducible analysis settings.
5. Add bull, bear and sideways regimes, drawdowns, recovery analysis and deterministic insights backed by the analysis records.

Subsequent work includes cross-asset rotation, valuation and macro conditioning with point-in-time data, advanced cycle models, portfolio rebalancing and AI integration. Lump sum and recurring contribution calculations can reuse the historical price engine.

## First release status

Completed the initial data, analytics and dashboard milestones. Providers have been exercised
against public downloads, and automated tests cover each milestone. The dashboard has also
been checked in a live browser with downloaded history.

Implemented cycle methods are configurable percentage reversal detection and calendar moving
averages. The chart engine supports line, bar, histogram, box, heatmap, normalized prices and
drawdowns. The CLI and dashboard export reproducible settings and provider provenance including
FX and CPI dependencies. The README records the verified coverage and source access limitations.

Subsequent milestones implemented current official India CPI downloads, provider diagnostics,
rotation, cash-flow simulation, monthly portfolios, point-in-time valuation conditioning,
additional distribution charts, exploratory cycle diagnostics and a read-only MCP server.
Hosted CI checks both supported Python versions on pushes and pull requests. Statistical
change-point models and Hidden Markov Models remain optional research extensions.

## Tracked roadmap

- [#1 Extend India CPI coverage with current official MoSPI series](https://github.com/mayank93/market-lens/issues/1)
- [#2 Add bounded provider retries and download diagnostics](https://github.com/mayank93/market-lens/issues/2)
- [#3 Add cross-asset rotation and correlation research](https://github.com/mayank93/market-lens/issues/3)
- [#4 Add historical lump-sum and SIP simulations](https://github.com/mayank93/market-lens/issues/4)
- [#5 Add portfolio allocation and periodic rebalancing](https://github.com/mayank93/market-lens/issues/5)
- [#6 Add valuation conditioning with point-in-time observations](https://github.com/mayank93/market-lens/issues/6)
- [#7 Extend distribution and contribution chart views](https://github.com/mayank93/market-lens/issues/7)
- [#8 Add exploratory long-term cycle diagnostics](https://github.com/mayank93/market-lens/issues/8)
- [#9 Expose cached Market Lens research through a read-only MCP server](https://github.com/mayank93/market-lens/issues/9)
- [#10 Enable hosted GitHub Actions checks with workflow-authorized authentication](https://github.com/mayank93/market-lens/issues/10)
- [#11 Download missing analysis history in one click and add requested stocks](https://github.com/mayank93/market-lens/issues/11)
- [#12 Improve local dashboard startup and connection diagnostics](https://github.com/mayank93/market-lens/issues/12)
- [#13 Add cache-only dashboard mode and document network dependencies](https://github.com/mayank93/market-lens/issues/13)
- [#14 Export an interactive research report that opens offline](https://github.com/mayank93/market-lens/issues/14)
- [#15 Resolve pandas timedelta warnings on Python 3.12](https://github.com/mayank93/market-lens/issues/15)
