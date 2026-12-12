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

Advanced chart types, valuation conditioning, rotation analytics, cash-flow and portfolio
backtesting, statistical cycle models and MCP remain in the roadmap.
