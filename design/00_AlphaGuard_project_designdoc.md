# Project Design Doc: AlphaGuard-US (Fundamental-Driven US Equities Automated Trading System)

**Authors:** Quant Architecture Team

**Status:** Approved

**Last Updated:** 2026-05-28

**Approved by:** Quant Architecture Team

**Approval Date:** 2026-05-28

---

## 1. Context and Scope

### Background

Traditional fundamental quantitative research often suffers from constraints in data ingestion velocity, parsing complexity, and look-ahead bias. Interacting directly with the SEC EDGAR API on an ad-hoc ticker basis frequently triggers rate-limiting blocks (exceeding the strict 10 requests/second threshold) and fails to address the survivorship bias caused by historical de-listings and corporate restructuring. Furthermore, vanilla financial datasets lack structured implementations capable of capturing sustained competitive advantages ("economic moats").

To systematically codify Warren Buffett's value investing philosophy into a robust, high-throughput, execution-ready system, we require an institutional-grade, point-in-time compliant infrastructure that handles raw SEC data, derives standardized moat metrics, and automates portfolio execution via Interactive Brokers (IBKR).

### Scope

This project covers the technical specification for **AlphaGuard-US**, focusing exclusively on the **United States Equity Market**.

* **In Scope:** High-throughput SEC EDGAR Bulk historical and incremental data pipeline using `edgartools`, Point-in-Time (PIT) relational factor layer using ClickHouse, cross-sectional portfolio optimizer with risk constraints, and a stateless execution state machine built against the IBKR TWS/Gateway API (`ibapi`).
* **Out of Scope:** Multi-asset expansion (Options, Futures), China A-Share data pipelines, intraday market microstructure signals, and low-latency/HFT market-making order routing.

---

## 2. Goals and Non-goals

### Goals

* **Absolute Elimination of Look-Ahead Bias:** Enforce strict Point-in-Time mapping where the historical backtesting engine traversing trade date $T$ can exclusively see fundamental vectors whose SEC publication date (`filing_date`) is strictly less than $T$.
* **High-Performance Localized Compute:** Synchronize and index the ~30GB SEC Bulk archive to local NVMe storage, compressing full-universe cross-sectional factor recalculations to under 15 minutes.
* **Systematized Economic Moat Selection:** Establish a standardized accounting mapping layer targeting high gross margins ($>40\%$), sustained growth in retained earnings, and capital efficiency (CapEx to Net Income ratio $<25\%$).
* **Robust, Slip-Controlled Execution:** Maintain an automated, self-healing connection loop with IB Gateway, executing quarterly cross-sectional rebalancing baskets using native VWAP/TWAP algorithmic anchor legs to maintain execution slippage below 15 bps.

### Non-goals

* **No Intraday High-Frequency Execution:** Portfolio rebalancing executes on a low-to-medium frequency horizon (quarterly or semi-annually). Millisecond-level networking optimizations are explicitly ignored.
* **Zero Third-Party Commercial Core API Dependencies:** Data ingestion relies entirely on raw, public SEC data feeds and transparent open-source parsers, eliminating structural recurring overhead costs.

---

## 3. Overview / Implementation Strategy

### Core Architecture Philosophy

The system implements a decoupled pipeline strategy: **Offline Bulk Ingestion & Parsing $\rightarrow$ High-Speed Local Factor Storage $\rightarrow$ Event-Driven Execution Routing**.

Instead of dynamically querying SEC infrastructure at runtime, a dedicated, low-cost offshore VPS extracts, standardizes, and packs raw XBRL/JSON submission streams into highly structured, lightweight Point-in-Time Parquet blocks. These blocks are downstream-synchronized to a localized ClickHouse engine, which exposes lightning-fast temporal-slice views to both the backtesting cluster and the live execution engine.

### Implementation Phases

* **Phase 1 (MVP Validation):** Establish the `edgartools` bulk sync framework. Map, extract, and clean core financial statements (Income Statement, Balance Sheet, Cash Flow) for the S&P 500 universe over a rolling 10-year period into a local Parquet partition matrix.
* **Phase 2 (Backtesting & Vector Engine):** Construct the cross-sectional portfolio optimizer in Python. Implement sector concentration limits ($\le 25\%$ per sector GICS mapping) and benchmark historical performances against the SPY ETF under strict PIT conditions.
* **Phase 3 (Live Order Routing):** Author a resilient, stateful asynchronous execution engine connecting to the IB Gateway API. Test transaction logic, automated position reconciliation, and NBBO regulatory snapshot processing within the IBKR Paper Trading sandbox.

---

## 4. Architecture Diagrams

The diagram below conceptualizes the system's end-to-end data processing boundaries, decoupled persistence model, and automated execution flow:

```mermaid
graph TD
    %% Data Ingestion & Transformation
    SEC[SEC EDGAR Bulk Feeds] -->|1. Bulk Downloader / Incremental Sync| VPS[Offshore Ingestion VPS]
    VPS -->|2. edgartools Local Bulk Storage| PyArrow[PyArrow + lxml Multiprocessing Engine]
    PyArrow -->|3. Extract Buffett Moat Accounting Vectors| PIT_Format[Point-in-Time Structured Factor Arrays]
    
    %% Persistence Layer
    PIT_Format -->|4. RSYNC / Compressed Parquet Streams| CH[(Localized ClickHouse Database)]
    YF[Yahoo Finance / EOD API] -->|Historical EOD Adjustments| CH
    
    %% Research & Strategy Layer
    CH -->|5. Historical Matrix Slices| Backtest[Event-Driven Vector Backtester]
    CH -->|6. T-0 Cross-Sectional Vector| Strategy[Live Fundamental Multi-Factor Selector]
    
    %% Production Execution Layer
    Strategy -->|7. Target Weight Matrix Output| Execution[IBKR Execution Daemon]
    IB_Gate[IB Gateway / TWS API] -->|8. Actual Positions Map via reqPositions| Execution
    Execution -->|9. Compute Portfolio Delta Vector| Algo_Order[PlaceOrder: Algorithmic TWAP / VWAP Legs]
    Algo_Order -->|10. Standard Execution Routine| IB_Gate

```

---

## 5. Key Design Decisions and Trade-offs

### Decision 1: Ad-hoc Ingestion (Ticker-based) vs. Local Bulk Storage Synchronization (Bulk Mode)

* **Selected:** **Local Bulk Data Mode (Scheme B)**
* **Trade-off:** Requires a ~30GB initial local disk space allocation and up-front processing overhead to download and structure the SEC database archive. However, it completely eliminates live runtime network dependencies, network latency variance, and the risk of unexpected IP bans from SEC rate-limiters. Most critically, bulk raw records contain de-listed, acquired, and Bankrupted company entries, providing **native protection against Survivorship Bias**—a non-negotiable metric for institutional backtesting.

### Decision 2: Analytical Data Warehouse Selection (ClickHouse vs. PostgreSQL/MySQL)

* **Selected:** **ClickHouse (Columnar DBMS)**
* **Trade-off:** ClickHouse exhibits weak row-level transactional mutation capabilities and lacks standard multi-table ACID transaction convenience. However, fundamental quant strategies require heavy cross-sectional spatial slices (e.g., querying 3,000 tickers across 40 metrics on a single trade day). Standard row-oriented RDBMS models fail heavily on these analytical aggregations once tables exceed millions of records. ClickHouse optimizes storage layouts column-by-column, compressing operational query speeds by several orders of magnitude ($100\times+$ acceleration), drastically shortening strategy search and execution-testing loops.

### Decision 3: Market Data Sourcing for Execution (Regulatory Market Snapshot vs. Continuous Live Streaming)

* **Selected:** **On-demand Regulatory Snapshots (`reqMktData` parameter 5 = True) followed by immediate cancellation**
* **Trade-off:** Constant live quote streaming provides uninterrupted visibility into order book depth, but it requires subscribing to continuous individual exchange networks (NYSE Network A, AMEX Network B, NASDAQ Network C) resulting in high static recurring monthly exchange fees. Since fundamental rebalancing operates on lower frequencies (quarterly), we only need a highly precise current National Best Bid and Offer (NBBO) midpoint price to calculate block order limit constraints. Utilizing the IBKR Regulatory Snapshot feature incurs a variable transactional charge of **$0.01 USD per snapshot request**, which represents a negligible operational expense compared to maintaining idle data-stream infrastructure.

---

## 6. Impact on Other Systems

* **Network and Local Compute Overhead:** Bulk sync routines execute on an asynchronous cron scheduler during off-market hours. Live production hours require zero outbound communication with the SEC, maintaining zero footprint on production execution bandwidth.
* **Rate Limits & Account Pacing Rules:** Excessive calls to the IB Gateway can result in `Pacing Violations` (API connection terminations). The execution layer implements a thread-safe token bucket rate controller to strictly enforce an outbound API transaction delay threshold ($\ge 11\text{ms}$ structural spacer between sequential `EClient` calls).

---

## 7. Alternatives Considered

| Alternative Solution | Advantages | Disadvantages | Decision |
| --- | --- | --- | --- |
| **Alternative 1: Commercial Fundamental API Providers** (e.g., Compustat, Sharadar) | Out-of-the-box point-in-time tables, zero maintenance cost on parsing infrastructure. | High recurring multi-thousand dollar API licensing fees; proprietary internal cleaning scripts act as black-boxes, restricting low-level custom XBRL mapping validation. | **Rejected.** Prevents the long-term target of creating a self-hosted, scalable, IP-independent proprietary quant stack. |
| **Alternative 2: Stateless In-Memory Data Analysis** (Pandas/Polars over local Parquet) | Zero deployment dependencies (no standalone database instances to manage). | As data sets scale over 20+ years, local system RAM capacity becomes a major physical bottleneck, making temporal range-joins complex to write cleanly in code. | **Rejected.** Permitted purely as a Phase 1 local prototype testing sandbox; final production infrastructure mandates standard ClickHouse schema abstractions. |

---

## 8. Security and Privacy

* **Secrets and Credential Masking:** High-security credentials—including IBKR Live/Paper Account IDs, TWS Port allocations, and SEC HTTP User-Agent identification signatures—**must never under any circumstances** be hardcoded into source code control repositories. They are isolated inside local, untracked environment configs (`.env`) parsed dynamically via runtime execution parameters (`os.getenv`).
* **Compliance Boundaries:** The infrastructure interacts exclusively with publicly available SEC filings and institutional market data. No PII (Personally Identifiable Information) or sensitive client metrics are processed.

---

## 9. Exceptions and Maintainability

### XBRL Label Non-Standardization ("Long-Tail Effect")

Small-cap issuers frequently utilize custom, non-standard taxonomies in their SEC filing reports (e.g., mapping an essential metric like "Revenue" into a non-standard custom structural tag).

* **Mitigation:** The ingestion parser handles field mapping errors via explicit soft-failing catch blocks (`try-except`). If an asset's data structures violate the required validation schema, the specific transaction entry is bypassed, flagged via `logging.warning`, and safely isolated from the current trading universe without crashing the master pipeline engine.

### IB Gateway Daily Structural Resets

The Interactive Brokers Gateway application terminates sessions and restarts daily at a pre-designated time (typically during early morning hours Eastern Time) to flush caches and verify security tokens.

* **Mitigation:** The connection manager implements a persistent heartbeat monitor looping over custom `EWrapper` connection errors (e.g., handling connection failure codes like `504: Not Connected`). The state machine detects drops, switches back into an initialization loop, and attempts reconnection intervals every 30 seconds until handshake confirmation is re-established prior to the pre-market opening bell.