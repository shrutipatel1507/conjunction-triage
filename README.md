![ConjunctionTriage banner](assets/banner.svg)

# 🛰️ ConjunctionTriage

### Risk-first satellite conjunction triage using Probability of Collision (Pc)

**Don't rank by distance. Rank by risk.**

---

ConjunctionTriage analyzes satellite close approaches and ranks them by **Probability of Collision (Pc)** instead of miss distance alone. It is a **human-in-the-loop decision-support system** that helps operators **identify, understand, verify, and audit** potentially risky conjunctions.

<!-- Add a dashboard screenshot or GIF here:
![Dashboard](docs/dashboard.png)
-->

## 📑 Table of Contents

- [Highlights](#-highlights)
- [Quick Start](#-quick-start)
- [How It Works](#-how-it-works)
- [Why Probability of Collision?](#-why-probability-of-collision)
- [Uncertainty Model](#-uncertainty-model)
- [Key Features](#-key-features)
- [Demo Walkthrough](#-demo-walkthrough)
- [API Endpoints](#-api-endpoints)
- [Technology Stack](#-technology-stack)
- [Limitations](#-limitations)
- [Future Scope](#-future-scope)
- [Team](#-team)

---

## ✨ Highlights

| 🎯 Risk Ranking | 📊 Pc Analysis | 🔬 Verification | 📋 Audit |
|---|---|---|---|
| Rank by collision probability | Covariance dilution sweep | Monte Carlo + Chan series | Human decisions logged |
| Not just miss distance | 0.5× → 3× | 2M / 20M samples | CSV export |

---

## ⚡ Quick Start

**1. Install all dependencies**

```bash
pip install -r requirements.txt
```

**2. Start the application**

```bash
python -m uvicorn app:app
```

**3. Open the dashboard** → **http://localhost:8000**

> ⏱️ Startup takes about **30 seconds** for ~2,000 objects.

**Run the tests**

```bash
python -m pytest tests
```

**Offline?** The app automatically falls back to a small simulated dataset.

**Force a fresh TLE download**

```bash
# Linux / macOS
rm data/tles.txt

# Windows
del data\tles.txt
```

---

## 🛰️ How It Works

```mermaid
flowchart TD
    A[CelesTrak TLEs] --> B["SGP4 propagation<br/>72 h, 60 s step"]
    B --> C["Perigee / apogee prefilter"]
    C --> D["KD-tree spatial screening"]
    D --> E["TCA refinement<br/>candidates with miss &lt; 20 km"]
    E --> F["RTN covariance estimation"]
    F --> G["Encounter-plane projection"]
    G --> H["Foster Pc"]
    H --> I["Pc-based ranking"]
    I --> J["Why Flagged + Dashboard + Audit"]
```

| Stage | What happens |
|---|---|
| **Ingest** | TLEs are pulled from CelesTrak (cached in `data/tles.txt`). |
| **Propagate** | SGP4 propagates all objects over 72 hours at 60-second steps. |
| **Screen** | Perigee/apogee prefilter, then KD-tree screening and TCA refinement. Only candidates with miss distance under 20 km continue. |
| **Uncertainty** | Assumed RTN covariance per object, based on object class and TLE age. |
| **Project** | Combined covariance is projected onto the encounter plane (perpendicular to relative velocity). |
| **Score** | Foster Pc is computed, then conjunctions are ranked by Pc. |
| **Explain & audit** | Dashboard shows a readable "Why Flagged" and records human decisions. |

---

## 🎯 Why Probability of Collision?

A smaller miss distance does **not** automatically mean higher collision risk. Pc also depends on:

- 📍 Position uncertainty
- 🚀 Relative velocity
- 📐 Encounter geometry
- 🛰️ Object size
- ⏱️ TLE age
- 📊 Covariance

**ConjunctionTriage ranks by Pc rather than distance alone**, so a 5 km miss with large, poorly known uncertainty can outrank a 1 km miss that is tightly constrained.

---

## 📐 Uncertainty Model

TLEs carry no covariance, so ConjunctionTriage uses assumed **1σ uncertainties** in:

```text
Radial • In-track • Cross-track
```

These depend on **object class** and **TLE age**. The two object covariances are combined and projected onto the encounter plane before Pc is calculated.

> **Why this matters:** a wider uncertainty cloud can change Pc significantly. A low Pc should not be read as "safe" without considering the underlying uncertainty assumptions. That is exactly why the dashboard exposes a covariance sweep.

---

## 📊 Key Features

### 🔴 Risk-Based Ranking
Conjunctions are ordered by **Pc**, not miss distance.

### 📈 Covariance Dilution
Pc is computed across a covariance scale range:

```text
0.5× → 1× → 1.5× → 2× → 2.5× → 3×
```

The dashboard plots the **Pc curve** and highlights the **maximum Pc** across the sweep.

### 🔬 Independent Verification
Cross-check the primary Foster Pc with:

| Method | Detail |
|---|---|
| **Monte Carlo** | 2 million or 20 million samples |
| **Analytical** | Independent Chan-series Pc calculation |

### 💥 Expected Loss

```text
Expected Loss = Pc × Object Value
```

Object priority is modeled as `Crewed > Active > Debris`. This is **advisory only** and never triggers autonomous action.

### 🧠 "Why Flagged?"
A readable explanation of the factors behind each conjunction's rank, instead of bare numbers.

### 📋 Human-in-the-Loop Audit
Operators record decisions through a simple workflow:

```text
Review → Escalate → Dismiss
```

Each audit record stores:

| Field | Description |
|---|---|
| Timestamp | When the decision was made |
| Operator | Who made it |
| Decision | Review / Escalate / Dismiss |
| Note | Free-text rationale |
| Pc at decision time | Snapshot of the computed value |

The computed Pc is **never changed** by an operator override. Records export to **CSV**.

### 🛰️ CDM Support
The assumed covariance model can be replaced with real **Conjunction Data Message (CDM)** covariance.

---

## 🎬 Demo Walkthrough

| Step | Action | What to show |
|---|---|---|
| **01 Compare** | Distance-ranked vs risk-ranked list | How the ordering changes |
| **02 DEMO-A** | Open **DEMO-A** | ~5 km miss distance, yet ranked near the top by risk |
| **03 Understand** | Open **Why Flagged** | The factors driving the rank |
| **04 Explore** | Move the covariance slider | How Pc responds |
| **05 Verify** | Run Monte Carlo + Chan series | Independent agreement with Foster Pc |
| **06 Audit** | Escalate, then open the **Audit Log** | Human decision tracking |

---

## 🔌 API Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/cdm` | Submit CDM covariance data |
| `POST` | `/cdm/ingest` | Ingest CDM data into the pipeline |

> With the app running, FastAPI's interactive docs are typically available at **http://localhost:8000/docs**.

---

## 🛠️ Technology Stack

| Technology | Purpose |
|---|---|
| 🐍 Python | Core processing |
| 🛰️ SGP4 | Orbital propagation |
| 🔢 NumPy | Numerical computation |
| 📐 SciPy | KD-tree and scientific calculations |
| ⚡ FastAPI | Backend / API |
| 📊 Monte Carlo | Pc verification |
| 🧮 Chan series | Independent Pc check |
| 🌐 CelesTrak | TLE data source |
| 🧪 Pytest | Testing |

---

## ⚠️ Limitations

> **ConjunctionTriage is a prototype decision-support system.**

- TLE accuracy is typically **km-class** and degrades with age.
- TLEs lack the covariance used by operational conjunction systems.
- Default covariance values are **assumptions**, not measurements.
- Hard-body radii are assumed from object class.
- No live operational CDM feed is currently used.
- Object classes are inferred from object names.
- Results may shift slightly between restarts because screening starts from the current time.

> [!CAUTION]
> **ConjunctionTriage must not be used as the sole basis for spacecraft maneuver decisions or any other safety-critical operation.** A human operator remains responsible for the final decision.

---

## 🚀 Future Scope

- [ ] Real-time CDM ingestion
- [ ] Higher-quality covariance data
- [ ] Historical conjunction tracking and Pc trend analysis
- [ ] Improved object classification
- [ ] Advanced uncertainty models
- [ ] Maneuver simulation
- [ ] Operational data integration

---

## 👥 Team

**Team ConjunctionTriage**

| | |
|---|---|
| 👩‍💻 **Shruti** | |
| 👩‍💻 **Muskaan** | |
| 👩‍💻 **Simrat** | |
| 👨‍💻 **Bhupati** | |

🤖 *Built with Claude Code, reviewed and committed by the team.*

---

<div align="center">

## 🛰️ ConjunctionTriage

### From close approaches → to risk-aware decisions.

**Don't rank by distance. Rank by risk.**

</div>
