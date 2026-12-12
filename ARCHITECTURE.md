# Architecture

The asset registry describes the asset, price basis, observation frequency, source and any compatible fallback. Providers produce normalized dates and positive observations. The cache records provenance alongside a series and keeps approved provider history on the local machine. Analytics consume normalized series independently of Streamlit, Plotly and the network.

Rolling horizons are calendar durations. Entry and exit anchors resolve on or before the assigned dates within a frequency-appropriate tolerance. Exact closing prices and independently configured averages are supported. Incomplete windows and windows with unusually large gaps are excluded. Currency conversion and inflation adjustment happen at the observation level before returns are computed.

The dashboard and CLI share the analysis configuration and calculation code. Historical insights describe the computed sample. Overlapping observations make the windows dependent, and historical cycle labels are retrospective.
