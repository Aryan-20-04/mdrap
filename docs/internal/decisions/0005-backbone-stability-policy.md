# Architecture Decision Record: Backbone Stability Policy

- **Date**: 2026-09-24
- **Status**: Accepted
- **Scope**: Core Architecture · Module Stability Contracts · API Evolution Policy
- **Deciders**: MDRAP Core Team

---

## 1. Context & Problem Statement

MDRAP has expanded from a lightweight, single-process market data pipeline into a multi-layered ecosystem comprising 72 Python modules, native C acceleration primitives, and multiple domain-specific engines across 12 architectural layers (detailed in [`docs/map.md`](../../map.md)).

These modules span a wide spectrum of maturity:
1. **Core Infrastructure**: Battle-tested pipeline components, quality validators, storage engines, and binary protocols with zero tolerance for breaking changes.
2. **Analytical & Feed Services**: Functional and well-tested services (REST APIs, feed handlers, analytics) that may evolve as new exchange protocols emerge.
3. **Exploratory & Experimental Tools**: Research scripts, alternative data extractors (SEC filings, vessel AIS tracking), and experimental trading SDKs undergoing active prototyping.

External developers, quantitative trading desks, and vendor integrators building on top of MDRAP require unambiguous, enforceable contracts regarding which interfaces are safe for production dependency versus which are subject to rapid iteration.

---

## 2. Decision: Explicit Module Stability Contracts (`__stability__`)

Every module in the `src/` directory must explicitly declare its stability tier via the module-level attribute `__stability__`:

```python
__stability__ = "stable"  # "stable" | "beta" | "experimental"
```

The three tiers are defined as follows:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                            STABILITY TIERS                                  │
├─────────────────┬─────────────────────────────────┬─────────────────────────┤
│ Tier            │ Guarantees                      │ Deprecation Requirement │
├─────────────────┼─────────────────────────────────┼─────────────────────────┤
│ stable          │ Public API frozen. Zero breaking│ Minimum 1 minor release │
│                 │ changes without formal cycle.   │ warning before removal. │
├─────────────────┼─────────────────────────────────┼─────────────────────────┤
│ beta            │ Fully tested & functional. May  │ Documented in CHANGELOG │
│                 │ evolve between minor releases.  │ across minor versions.  │
├─────────────────┼─────────────────────────────────┼─────────────────────────┤
│ experimental    │ No backward compatibility       │ None. May change or be  │
│                 │ guarantees. Rapid iteration.    │ removed without notice. │
└─────────────────┴─────────────────────────────────┴─────────────────────────┘
```

### 2.1 `stable` Tier
- **Definition**: Mission-critical platform backbone. The public API surface (exported classes, method signatures, parameter names, return types) is frozen.
- **Breaking Changes**: Strictly prohibited in patch releases. Any breaking alteration requires a formal deprecation period lasting at least one minor release cycle (`vX.Y -> vX.Y+1`) where a runtime `DeprecationWarning` is emitted before removal.
- **Covered Modules**:
  - Core Pipeline: [`models.py`](../../../src/mdrap/models.py), [`gateway.py`](../../../src/mdrap/gateway.py), [`quality.py`](../../../src/mdrap/quality.py), [`reconciliation.py`](../../../src/mdrap/reconciliation.py), [`pipeline.py`](../../../src/mdrap/pipeline.py), [`metrics.py`](../../../src/mdrap/metrics.py), [`config.py`](../../../src/mdrap/config.py), [`rules.py`](../../../src/mdrap/rules.py).
  - Storage & Audit: [`storage.py`](../../../src/mdrap/storage.py), [`archive.py`](../../../src/mdrap/archive.py), [`security.py`](../../../src/mdrap/security.py), [`audit_format.py`](../../../src/mdrap/audit_format.py).
  - Delivery Protocols: [`shm.py`](../../../src/mdrap/shm.py), [`protocol.py`](../../../src/mdrap/protocol.py), [`service.py`](../../../src/mdrap/service.py).
  - Native Hot Path: [`fastpath.py`](../../../src/mdrap/fastpath.py), [`fastpath.c`](../../../src/mdrap/fastpath.c).
  - Extension Interfaces: [`adapters/__init__.py`](../../../src/adapters/__init__.py), [`protocols.py`](../../../src/mdrap/protocols.py).

### 2.2 `beta` Tier
- **Definition**: Production-grade and covered by comprehensive automated tests, but subject to ergonomic refinements or protocol adjustments across minor versions.
- **Breaking Changes**: Permitted across minor version bumps (`v2.1 -> v2.2`), provided all changes are thoroughly documented in [`CHANGELOG.md`](../../../CHANGELOG.md).
- **Covered Modules**:
  - Analytics & Quantitative: [`analytics.py`](../../../src/mdrap/analytics.py), [`depth.py`](../../../src/mdrap/depth.py), [`columnar.py`](../../../src/mdrap/columnar.py), `backtest.py` (pruned), [`features.py`](../../../src/mdrap/features.py), `options.py` (pruned), `risk.py` (pruned).
  - Feeds & Ingestion: [`ws_feed.py`](../../../src/mdrap/ws_feed.py), [`polygon_feed.py`](../../../src/mdrap/polygon_feed.py), [`databento_feed.py`](../../../src/mdrap/databento_feed.py), [`live.py`](../../../src/mdrap/live.py).
  - Client & Server Interfaces: [`api.py`](../../../src/mdrap/api.py), [`client.py`](../../../src/mdrap/client.py), [`cli.py`](../../../cli.py), `navigator.py` (pruned).

### 2.3 `experimental` Tier
- **Definition**: Exploratory prototypes, cutting-edge research modules, and incubating features under active design.
- **Breaking Changes**: No guarantees whatsoever. Classes, functions, or entire modules may be renamed, restructured, or eliminated without notice between any release.
- **Covered Modules**:
  - Alternative Data: `research.py` (pruned) (SEC EDGAR), `news.py` (pruned), `vessel.py` (pruned) (AIS tracking).
  - Advanced Trading Tools: `tca.py` (pruned), `strategy_sdk.py` (pruned), `trading_cli.py` (pruned).

---

## 3. Promotion Policy & Criteria

New modules added to MDRAP default to `experimental` upon entry. To be promoted to a higher stability tier, a module must satisfy rigorous criteria:

```mermaid
stateDiagram-v2
    [*] --> experimental : New Module Added
    
    experimental --> beta : Criteria Met:\n- Unit test coverage >= 85%\n- Full docstrings & typing\n- Real-world validation
    
    beta --> stable : Criteria Met:\n- 1+ minor release without API change\n- Test coverage >= 90%\n- Zero external dependencies\n- Architecture team sign-off
    
    stable --> deprecated : Superseded / Deprecated\n(Emits DeprecationWarning)
    deprecated --> [*] : Removed (Next Minor/Major)
```

1. **Promotion from `experimental` to `beta`**:
   - Automated unit test coverage $\ge 85\%$.
   - Complete type annotations and docstrings conforming to project standards.
   - Demonstrated utility in either test harnesses or reference starter architectures.

2. **Promotion from `beta` to `stable`**:
   - Deployed across at least one full minor release cycle with zero public API alterations.
   - Automated test coverage $\ge 90\%$ including edge cases and fuzz tests.
   - Adherence to zero-external-dependency rule (standard library + `rich` only).
   - Approval by the MDRAP Core Architecture Review team.

---

## 4. Consequences & Enforcement

### Positive Consequences
- **Clear Integrator Contracts**: Institutional users and trading desks can safely build against `stable` modules without fear of silent breaks during platform upgrades.
- **Rapid Innovation**: Research and alpha development can proceed unencumbered in `experimental` modules without imposing backward-compatibility burdens on the core pipeline.
- **Automated Verification**: Tooling and linters can introspect `sys.modules[mod].__stability__` to generate dependency audit reports for external deployments.

### Negative Consequences / Trade-offs
- Core team must maintain strict backward compatibility and migration shims for `stable` modules even when better ergonomics are discovered.
- Contribution overhead: contributors must understand stability tier expectations when submitting new code.

### Governance in Contribution Workflow
- All new modules submitted via Pull Requests must declare the `__stability__` attribute.
- Documented in [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).
- Architectural layer mapping documented and maintained in [`docs/map.md`](../../map.md).
