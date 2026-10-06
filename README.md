![ConjunctionTriage banner](assets/banner.svg)

# 🛰️ ConjunctionTriage

### Risk-first satellite conjunction triage using Probability of Collision (Pc)

> **Don't rank by distance. Rank by risk.**

ConjunctionTriage analyzes satellite close approaches and ranks them by **Probability of Collision (Pc)** instead of miss distance alone. It is a **human-in-the-loop decision-support system** that helps operators **identify, understand, verify, and audit** potentially risky conjunctions.

---

## 🧭 Navigation

[✨ Highlights](#-highlights) · [⚡ Quick Start](#-quick-start) · [🛰️ How It Works](#️-how-it-works) · [🎯 Why Pc?](#-why-probability-of-collision) · [📐 Uncertainty](#-uncertainty-model) · [📊 Features](#-key-features) · [🎬 Demo](#-demo-walkthrough) · [🔌 API](#-api-endpoints) · [🗂️ Structure](#️-project-structure) · [🛠️ Stack](#️-technology-stack) · [⚠️ Limitations](#️-limitations) · [🚀 Roadmap](#-future-scope) · [👥 Team](#-team)

---

## ✨ Highlights

| 🎯 Risk Ranking | 📊 Pc Analysis | 🔬 Verification | 📋 Audit |
|:---:|:---:|:---:|:---:|
| Rank by collision probability | Covariance dilution sweep | Monte Carlo + Chan series | Human decisions logged |
| *Not just miss distance* | *0.5× → 3×* | *2M samples (20M via API)* | *CSV export* |

---

## ⚡ Quick Start

### 1️⃣ Clone the repository

```bash
git clone https://github.com/shrutipatel1507/conjunction-triage.git
cd conjunction-triage
```

### 2️⃣ Install dependencies

```bash
pip install -r requirements.txt
```

### 3️⃣ Start the application

```bash
python -m uvicorn app:app
```

### 4️⃣ Open the dashboard

👉 **http://localhost:8000**

> ⏱️ **Startup takes up to about a minute** for ~2,000 objects (a first run also downloads the TLEs).

### 🧪 Run the tests

```bash
python -m pytest tests
```

### 🌐 Offline or want fresh data?

- **Offline?** The app falls back to the stale cache, then the committed seed file (about 300 objects), then a small simulated set.
- **Force a fresh TLE download** by deleting the cache:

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
    A["🌐 CelesTrak TLEs"] --> B["🛰️ SGP4 propagation<br/>72 h, 60 s step"]
    B --> C["🔎 Perigee / apogee prefilter"]
    C --> D["🌲 KD-tree spatial screening"]
    D --> E["⏱️ TCA refinement<br/>candidates with miss &lt; 20 km"]
    E --> F["📐 RTN covariance estimation"]
    F --> G["🎯 Encounter-plane projection"]
    G --> H["🧮 Foster Pc"]
    H --> I["🔴 Pc-based ranking"]
    I --> J["🧠 Why Flagged + 📊 Dashboard + 📋 Audit"]
```

| Stage | What happens |
|:---|:---|
| 🌐 **Ingest** | TLEs are pulled from CelesTrak and cached in `data/tles.txt`. |
| 🛰️ **Propagate** | SGP4 propagates all objects over 72 hours at 60-second steps. |
| 🔎 **Screen** | Perigee/apogee prefilter, then KD-tree screening and TCA refinement. Only candidates with a miss distance under 20 km continue. |
| 📐 **Uncertainty** | Assumed RTN covariance per object, based on object class and TLE age. |
| 🎯 **Project** | The combined covariance is projected onto the encounter plane (perpendicular to relative velocity). |
| 🧮 **Score** | Foster Pc is computed, then conjunctions are ranked by Pc. |
| 🧠 **Explain & audit** | The dashboard shows a readable "Why Flagged" and records human decisions. |

---

## 🎯 Why Probability of Collision?

A smaller miss distance does **not** automatically mean higher collision risk. Pc also depends on:

| Factor | Why it matters |
|:---|:---|
| 📍 **Position uncertainty** | A large uncertainty cloud can overlap the other object even at a long miss distance. |
| 🚀 **Relative velocity** | Changes how long the objects stay close and how the encounter plane is oriented. |
| 📐 **Encounter geometry** | Determines how the combined covariance projects onto the encounter plane. |
| 🛰️ **Object size** | Larger hard-body radius means a larger collision cross-section. |
| ⏱️ **TLE age** | Older TLEs are less accurate, so uncertainty grows. |
| 📊 **Covariance** | The shape and size of the uncertainty directly drive Pc. |

**ConjunctionTriage ranks by Pc, not distance alone**, so a 5 km miss with large, poorly known uncertainty can outrank a 1 km miss that is tightly constrained.

### 🧮 The Foster method

In the encounter plane, Pc is the integral of the combined 2D Gaussian position uncertainty over the circular hard-body region:

$$
P_c = \frac{1}{2\pi\sigma_x\sigma_z}\iint_{x^2+z^2 \le R^2} \exp\left[-\frac{1}{2}\left(\frac{(x-x_m)^2}{\sigma_x^2}+\frac{(z-z_m)^2}{\sigma_z^2}\right)\right] dx\,dz
$$

where $R$ is the combined hard-body radius and $(x_m, z_m)$ is the miss vector in the encounter plane.

---

## 📐 Uncertainty Model

TLEs carry no covariance, so ConjunctionTriage uses assumed **1σ uncertainties** in three directions:

| 🔵 Radial | 🟢 In-track | 🟠 Cross-track |
|:---:|:---:|:---:|

These depend on **object class** and **TLE age**. The two object covariances are combined and projected onto the encounter plane before Pc is calculated.

> [!IMPORTANT]
> A wider uncertainty cloud can change Pc significantly. A low Pc should not be read as "safe" without considering the underlying uncertainty assumptions. That is exactly why the dashboard exposes a covariance sweep.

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

Cross-check the primary Foster Pc with two independent methods:

| Method | Detail |
|:---|:---|
| 🎲 **Monte Carlo** | 2 million samples in the dashboard (20 million via the API) |
| 🧮 **Analytical** | Independent Chan-series Pc calculation |

### 💥 Expected Loss

```text
Expected Loss = Pc × Object Value
```

Object priority is modeled as **Crewed > Active > Debris**.

> [!NOTE]
> Expected Loss is **advisory only** and never triggers autonomous action.

### 🧠 "Why Flagged?"
A readable explanation of the factors behind each conjunction's rank, instead of bare numbers.

### 📋 Human-in-the-Loop Audit

Operators record decisions through a simple workflow:

```text
Review → Escalate → Dismiss
```

| Field | Description |
|:---|:---|
| 🕒 **Timestamp** | When the decision was made |
| 👤 **Operator** | Who made it |
| ✅ **Decision** | Review / Escalate / Dismiss |
| 📝 **Note** | Free-text rationale |
| 📊 **Pc at decision time** | Snapshot of the computed value |

The computed Pc is **never changed** by an operator override. Records export to **CSV**.

### 🛰️ CDM Support
The assumed covariance model can be replaced with real **Conjunction Data Message (CDM)** covariance.

---

## 🎬 Demo Walkthrough

| Step | Action | What to show |
|:---:|:---|:---|
| **01** 🔀 | **Compare** distance-ranked vs risk-ranked list | How the ordering changes |
| **02** 🛰️ | Open **DEMO-A** | ~5 km miss distance, yet ranked near the top by risk |
| **03** 🧠 | Open **Why Flagged** | The factors driving the rank |
| **04** 🎚️ | Move the **covariance slider** | How Pc responds |
| **05** 🔬 | Run **Monte Carlo + Chan series** | Independent agreement with Foster Pc |
| **06** 📋 | **Escalate**, then open the **Audit Log** | Human decision tracking |

---

## 🧰 More Tools

- **Two-object checker:** pick any two tracked objects (name or NORAD id) and get their closest approach over 72 h, Pc, a "why" text and a Verify button. It is not added to the ranked list or audit log unless you click "Add to triage list".
- **Triage-quality chart:** compares how many alerts you must review to capture 90% of risk when ranking by distance versus by Pc. It is **simulated under our own uncertainty model** (positions drawn from our assumed covariances, with the hard-body radius enlarged if collisions would be too few). It shows how well each ordering works, not a real-world guarantee.
- **Manoeuvre what-if:** a rough estimate of how a small in-track burn about 24 h before closest approach would change the miss and Pc (a linear in-track shift, about 3 x burn x time). Advice only, not a manoeuvre plan.
- **By-object view:** lists each object's events and total risk, searchable by name or NORAD id.
- **Hash-chained audit log:** each decision is linked to the previous one by SHA-256, and `/audit/verify` reports the first broken row. Limit: removing the *last* rows cannot be detected unless you have noted the head hash, which the audit window shows.
- **TLE fallback order:** fresh cache, live CelesTrak (a failed group is skipped and the source says "partial"), stale cache, a committed seed file (`data/seed_tles.txt`, about 300 older objects, so uncertainty is larger), then a 50-object simulation. The header always shows which source is in use.

---

## 🔌 API Endpoints

| Method | Endpoint | Purpose |
|:---:|:---|:---|
| `GET` | `/events` | All events, ranked by Pc |
| `GET` | `/events/{id}` | Event detail at a chosen `sigma_scale` |
| `POST` | `/events/{id}/override` | Reviewed / escalated / dismissed, with note and operator |
| `POST` | `/events/{id}/verify` | Monte Carlo and Chan-series check of Pc |
| `GET` | `/events/{id}/whatif` | Advice-only in-track burn estimate |
| `POST` | `/analyze` | Check any two objects (`GET /analyze/{id}`, `POST /analyze/{id}/add`) |
| `GET` | `/objects` | Search tracked objects by name or NORAD id |
| `GET` | `/triage-proof` | Simulated risk captured vs alerts reviewed |
| `GET` | `/audit`, `/audit.csv`, `/audit/verify` | Audit log, CSV export, hash-chain check |
| `GET` | `/assumptions` | All assumptions and scale numbers |
| `POST` | `/cdm` | Submit CDM covariance for an event |
| `POST` | `/cdm/ingest` | Create an event from a CDM |

> 💡 With the app running, FastAPI's interactive docs are typically available at **http://localhost:8000/docs**.

---

## 🗂️ Project Structure

```text
conjunction-triage/
├── app.py              # FastAPI application and API routes
├── config.py           # Configuration and assumptions
├── tles.py             # TLE loading and caching
├── screen.py           # Conjunction screening
├── pc.py               # Probability of Collision calculations
├── explain.py          # "Why Flagged" explanations
├── demo.py             # Demo scenarios (e.g. DEMO-A)
├── static/
│   └── index.html      # Dashboard UI
├── tests/              # Pytest test suite
├── assets/
│   └── banner.svg      # README banner
├── data/
│   ├── seed_tles.txt   # Committed fallback TLEs (~300 objects)
│   └── tles.txt        # Cached TLE data (not committed)
└── requirements.txt    # Python dependencies
```

---

## 🛠️ Technology Stack

| Technology | Purpose |
|:---|:---|
| 🐍 **Python** | Core processing |
| 🛰️ **SGP4** | Orbital propagation |
| 🔢 **NumPy** | Numerical computation |
| 📐 **SciPy** | KD-tree and scientific calculations |
| ⚡ **FastAPI** | Backend / API |
| 🎲 **Monte Carlo** | Pc verification |
| 🧮 **Chan series** | Independent Pc check |
| 🌐 **CelesTrak** | TLE data source |
| 🧪 **Pytest** | Testing |

---

## ⚠️ Limitations

> **ConjunctionTriage is a prototype decision-support system.**

- 📉 TLE accuracy is typically **km-class** and degrades with age.
- 📊 TLEs lack the covariance used by operational conjunction systems.
- 🧪 Default covariance values are **assumptions**, not measurements.
- 🛰️ Hard-body radii are assumed from object class.
- 📡 No live operational CDM feed is currently used.
- 🏷️ Object classes are inferred from object names.
- 🔄 Results may shift slightly between restarts because screening starts from the current time.

> [!CAUTION]
> **ConjunctionTriage must not be used as the sole basis for spacecraft maneuver decisions or any other safety-critical operation.** A human operator remains responsible for the final decision.

---

## 🚀 Future Scope

- [ ] 📡 Real-time CDM ingestion
- [ ] 📊 Higher-quality covariance data
- [ ] 🕰️ Historical conjunction tracking and Pc trend analysis
- [ ] 🏷️ Improved object classification
- [ ] 🧠 Advanced uncertainty models
- [ ] 🛠️ Full maneuver planning (only a rough what-if estimate exists today)
- [ ] 🔗 Operational data integration

---

## 👥 Team

### **Team ConjunctionTriage**

| 👩‍💻 Shruti | 👩‍💻 Muskaan | 👩‍💻 Simrat | 👨‍💻 Bhupati |
|:---:|:---:|:---:|:---:|

🤖 *Built with Claude Code, reviewed and committed by the team.*

---

## 🛰️ ConjunctionTriage

### From close approaches → to risk-aware decisions.

**Don't rank by distance. Rank by risk.**
