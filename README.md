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

A navigation panel on the left groups the pages. A card under it always shows the current market and its TAM.

| Page | What you do |
|---|---|
| 🤖 **Market agent** | Type a question, or click a suggestion, then **Ask the agent**. It checks the ready-made markets, then the market library (anything researched in the last 24 hours), and otherwise researches live. |
| 📊 **The answer** | Read the TAM and its likely range. Use ◀ 1 2 3 4 5 ▶ to page through: how each customer type adds up, how sure we are, TAM → SAM → SOM, the formula, and the data gaps. |
| 🎚️ **Test assumptions** | Pick the customer types, fill in missing data, and move the 4 biggest levers. The answer updates at once. |
| 🔍 **Evidence & sources** | Page through the sources and links, every input's evidence label, the arithmetic, the two-method check, the simulation and the agent's research log. |
| 💬 **Ask the analyst** | Get a simple explanation or an investor-style challenge, or ask what-ifs in chat. |
| 🗂️ **Market library** | Open one of the last 10 researched markets (shared by all users and refreshed after 24 hours), or a ready-made market. |
| 🧮 **Quick calculator** | Get a 30-second TAM for any market. |
| ⬇️ **Downloads** | Get the Excel model, PDF, JSON market pack, or a Teams agent knowledge file. |
| ❓ **How to use** | Read the step-by-step guide, tips for writing questions, and what the labels mean. |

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

Run the checks: `python -m pytest -q` (14 tests: the engine against hand calculations, plus the AI guardrails).

## 4. Put it online for free (Streamlit Community Cloud)

1. Push this folder to a GitHub repository.
2. Go to **share.streamlit.io**, sign in with GitHub, then click **Create app → Deploy a public app from GitHub**.
3. Choose your repository, branch `main`, main file `app.py`. Under **Advanced settings**, pick Python 3.12.
4. In **Advanced settings → Secrets**, paste `GROQ_API_KEY = "gsk_..."` (free key from console.groq.com).
5. Click **Deploy**. You get a link like `https://ps-market-sizer.streamlit.app`.

## 5. AI providers (free, no paid keys)

The app tries the providers in this order and uses the first one that answers. If none do, it falls back to offline rules, so the demo never breaks.

| Order | Provider | Secret name | Cost |
|---|---|---|---|
| 1 | Company endpoint, e.g. Azure OpenAI | `CUSTOM_AI_BASE_URL`, `CUSTOM_AI_KEY` | company |
| 2 | Groq (recommended) | `GROQ_API_KEY` | free tier, no card |
| 3 | Google Gemini | `GEMINI_API_KEY` | free tier |
| 4 | Pollinations (no sign-up) | none: works out of the box | free |
| 5 | Offline rules | none | free |

Pollinations is an open-source community project. Only public market data and the user's question are sent to them. To switch them off, add `NO_SIGNUP_AI = "off"` to the secrets.

GitHub Models is not used: GitHub retired it on 30 July 2026.

**Live research** uses the World Bank API and Wikipedia, which need no key. For whole-web search, add a free `TAVILY_API_KEY`.

A researched number is labelled *Sourced* only if both of these hold:
- the AI quotes the sentence it came from, and
- the app finds that exact sentence, with that number, in the page it fetched.

Anything else is labelled an *Assumption*.

Model names can be changed with `GROQ_MODEL`, `GEMINI_MODEL` and `CUSTOM_AI_MODEL`.

**Guardrails:**
- The AI only sees the model's own inputs and sources.
- It is told never to invent figures, sources or URLs.
- What-if changes it proposes are checked, then calculated by the engine.
- Researched numbers are kept only if the quoted sentence and number are found in the fetched page.

## 6. Add a new market (reuse)

- **In the app:** open **Live AI research**, or ask about a new market on **Start here**. Check the assumptions, then download the JSON market pack from **Downloads**.
- **Permanently:** copy `data/packs/fin_modelling_usa.json`, change the segments, inputs and sources, and save it in `data/packs/`. The app loads every JSON file there and checks it on start: a sourced input with no source, or low > high, stops the app with a clear message.

## 7. Project structure

```
app.py                  Streamlit user interface
tam/engine.py           all calculations (bottom-up, top-down, SAM/SOM, Monte Carlo, tornado, flags)
tam/packs.py            loads and validates market packs
tam/ai.py               AI provider chain, prompts, guardrails, offline fallback, connection test
tam/cache.py            market library: last 10 researched markets, 24-hour freshness
tam/research.py         live AI research (World Bank, Wikipedia, optional web search) with quote checks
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

## Methodology (summary)

- **Bottom-up TAM** = Σ over customer segments of (number of buyers × share that buys in a year × units per buyer) × price per unit. For IT/BPO services the unit is one full-time analyst (FTE) and the price is the onshore wage × an offshore price ratio.
- **Cross-check**: a top-down labour-pool or sales-volume check, plus a "share of household spending" sense check from the World Bank.
- **Range**: Monte Carlo (3,000 draws over each input's low/base/high) gives P10 / P50 / P90. A tornado chart shows sensitivity to each input.
- **SAM / SOM**: TAM × share you can serve today × share winnable in 3 years.
- **Labels**: every input is tagged Sourced, Derived, Proxy, Assumption, Missing or Your input. Every sourced figure has a link, publisher and date. The live agent only accepts a number if its quote is found in the source page.
- All arithmetic runs in Python (`tam/engine.py`) and in the Excel export as live formulas. The AI never calculates the TAM.

## Sample output

See `examples/`: `Example_TAM_USA_2025.pdf` (one-page summary), `.xlsx` (live formulas, sources, assumptions, sensitivity) and the agent knowledge file. Every market in the app can be exported the same way from **Downloads**.

## Known limitations and next steps

- Live research uses free public sources (World Bank, REST Countries, Wikipedia; Tavily if a key is added). Niche markets often lack a verifiable price or volume, so those inputs are labelled assumptions or AI benchmarks and should be checked.
- Free AI providers (Groq / Gemini / Pollinations) can be slow or rate-limited; the app falls back down the chain and to offline rules.
- The market library is stored on the free host's disk, so it resets when the app restarts.
- Currency is USD; local-currency conversion and paid databases (Statista, IBISWorld) are not included.
- Next: company Copilot / Azure OpenAI endpoint, more country packs, PPP/FX conversion, and saved user workspaces.
