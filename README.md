# PS Market Sizer

A web app that turns a market question into a **Total Addressable Market (TAM)** estimate you can trace, test and defend.
Built for the Prism Sprint hackathon by Preferred Square.

> *"What is the annual TAM for outsourced financial modelling for US private equity firms in 2025?"*
> → AI reads the question → the Python engine calculates → every input shows its source, date and evidence type → you move the sliders and the TAM updates instantly.

**Demo market:** outsourced financial modelling and valuation services.
- **United States:** full pack. Every firm count comes from SEC, FINRA, the Census Bureau or BLS.
- **United Kingdom, India and Saudi Arabia:** partial packs. Gaps are flagged as *missing*.

---

## 1. Using the app (user guide)

| Step | Where | What you do |
|---|---|---|
| 1 | Sidebar → **Ask your question** | Type a question in plain English and click **Interpret with AI**. The app picks the market and customer segments. |
| 2 | Sidebar → **Check the setup** | Confirm the service, geography and segments. Base year, currency and units are shown. |
| 3 | **Overview** tab | See the TAM, its realistic range, the top-down cross-check, SAM/SOM, the formula and every data gap. |
| 4 | **Assumptions** tab | Move any slider or type any number. The TAM updates at once. Pink **Missing** inputs need a value. |
| 5 | **Sensitivity** tab | See which inputs move the TAM most (tornado), the simulated range (P10–P90), scenarios and the two-method comparison. |
| 6 | **Sources & audit** tab | Check every source link and date, the evidence type of every input, and the step-by-step arithmetic. |
| 7 | **AI Analyst** tab | **Explain this TAM**, **Challenge my TAM** (investor-style critique), ask what-if questions in chat, or **Draft a new market**. |
| 8 | **Quick calculator** tab | Get a fast TAM for any market: accounts × contract value × share that needs the service. |
| 9 | **Export** tab | Download the Excel model (live formulas), a one-page PDF, the JSON market pack, or a knowledge file for a Copilot Studio agent. |

**Evidence labels:** **Sourced** (public statistic with link and date) · **Derived** (arithmetic on sourced figures) · **Proxy** (a stand-in from another market) · **Assumption** (judgement; change it) · **Missing** (no value yet) · **Your input** (you changed it).

## 2. Method

```
Price per FTE = onshore analyst wage × outsourced price ratio
TAM (bottom-up) = Σ segments [ firms × share with an outsourceable need × FTE of work per firm ] × price per FTE
TAM (top-down)  = analyst jobs × share in target industries × share of work outsourceable × price per FTE
SAM = TAM × serviceable share        SOM = SAM × obtainable share (3 years)
```

- **Unit:** USD per year, nominal, base-year prices. One FTE is one analyst-equivalent of work.
- **Range:** 3,000 Monte Carlo draws. Each uncertain input is drawn from a triangle (low, base, high) with a fixed seed, so the result repeats exactly. *Extreme* low/high put every input at its end at once.
- **Why bottom-up:** a top-down share of a big industry number cannot be defended. Customer counts × spend can be checked line by line.
- **AI never calculates.** All arithmetic is in `tam/engine.py`, and the Excel export repeats it as formulas.

## 3. Run it on your computer

```bash
pip install -r requirements.txt
streamlit run app.py
```
The app works with no AI key, using offline rules. To turn on the AI, copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and add a key (see section 5).

Run the checks: `python -m pytest -q` (13 tests compare the engine with hand calculations).

## 4. Put it online for free (Streamlit Community Cloud)

1. Push this folder to a GitHub repository.
2. Go to **share.streamlit.io**, sign in with GitHub, then click **Create app → Deploy a public app from GitHub**.
3. Choose your repository, branch `main`, main file `app.py`. Under **Advanced settings**, pick Python 3.12.
4. In **Advanced settings → Secrets**, paste `GITHUB_TOKEN = "github_pat_..."`.
5. Click **Deploy**. You get a link like `https://ps-market-sizer.streamlit.app`.

## 5. AI providers (free, no paid keys)

The app tries the providers in this order and uses the first one that answers. If none do, it falls back to offline rules, so the demo never breaks.

| Order | Provider | Secret name | Cost |
|---|---|---|---|
| 1 | Company endpoint, e.g. Azure OpenAI | `CUSTOM_AI_BASE_URL`, `CUSTOM_AI_KEY` | company |
| 2 | GitHub Models | `GITHUB_TOKEN` (fine-grained token, *Models: read*) | free, rate-limited |
| 3 | Groq | `GROQ_API_KEY` | free tier |
| 4 | Google Gemini | `GEMINI_API_KEY` | free tier |
| 5 | Offline rules | none | free |

Model names can be changed with `GITHUB_MODEL`, `GROQ_MODEL`, `GEMINI_MODEL` and `CUSTOM_AI_MODEL`.

**Guardrails:**
- The AI only sees the model's own inputs and sources.
- It is told never to invent figures, sources or URLs.
- What-if changes it proposes are checked, then calculated by the engine.
- Drafted market packs have every count set to *missing*, and any URL is removed.

## 6. Add a new market (reuse)

- **In the app:** AI Analyst → **Draft a new market**. Fill in the missing counts in Assumptions, then Export → JSON.
- **Permanently:** copy `data/packs/fin_modelling_usa.json`, change the segments, inputs and sources, and save it in `data/packs/`. The app loads every JSON file there and checks it on start: a sourced input with no source, or low > high, stops the app with a clear message.

## 7. Project structure

```
app.py                  Streamlit user interface
tam/engine.py           all calculations (bottom-up, top-down, SAM/SOM, Monte Carlo, tornado, flags)
tam/packs.py            loads and validates market packs
tam/ai.py               AI provider chain, prompts, guardrails, offline fallback
tam/exports.py          Excel (formulas), PDF one-pager, agent knowledge file
tam/theme.py            Preferred Square colours and styles
data/packs/*.json       market packs: inputs, ranges, evidence type, sources with links and dates
tests/                  automated checks
```

## 8. Data rules followed

- Public data only.
- Every sourced figure has a link and access date (10 Dec 2026).
- No paywalled data and no fabricated citations.
- Proxies and assumptions are labelled, with ranges.
- Known caveats ship inside each pack and appear in the app, PDF and Excel.
