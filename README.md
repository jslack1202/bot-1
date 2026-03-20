# OTE + FVG Trading Bot

Automated futures bot — TradingView alerts → FastAPI server on Railway → Tradovate execution.

**Strategy:** Fair Value Gap (FVG) + Optimal Trade Entry (OTE 61.8–79% fib zone)  
**Market:** ES / NQ futures (5-minute chart)  
**Risk:** $35 max per trade | $105 daily loss limit | 3:1 minimum R:R

---

## Stack

```
TradingView (Pine Script)
    ↓  POST /webhook  (JSON + secret header)
Railway (FastAPI server — always on)
    ↓  REST API
Tradovate (order execution)
```

---

## Local Setup

```bash
git clone https://github.com/YOUR_USERNAME/ote-fvg-bot
cd ote-fvg-bot

python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env            # Fill in your credentials
uvicorn app.main:app --reload
```

Health check: http://localhost:8000/health

---

## Deploy to Railway

1. Push this repo to GitHub
2. Go to [railway.app](https://railway.app) → New Project → Deploy from GitHub repo
3. Select your repo
4. Add environment variables (copy from `.env.example`) in Railway dashboard → Variables tab
5. Railway auto-deploys on every `git push`

Your webhook URL will be:  
`https://YOUR-APP.railway.app/webhook`

---

## TradingView Alert Setup

In TradingView, create two alerts (one long, one short):

**Alert condition:** `OTE+FVG Auto Strategy [ES/NQ 5m]` → `LONG Entry` / `SHORT Entry`

**Webhook URL:** `https://YOUR-APP.railway.app/webhook`

**Message (Long):**
```json
{
  "action": "buy",
  "symbol": "MNQH5",
  "quantity": 1,
  "entry_price": {{close}},
  "stop_loss": {{plot_0}},
  "take_profit": {{plot_1}},
  "take_profit2": {{plot_2}},
  "take_profit3": {{plot_3}}
}
```

**Message (Short):**
```json
{
  "action": "sell",
  "symbol": "MNQH5",
  "quantity": 1,
  "entry_price": {{close}},
  "stop_loss": {{plot_0}},
  "take_profit": {{plot_1}},
  "take_profit2": {{plot_2}},
  "take_profit3": {{plot_3}}
}
```

**Notifications tab:** Enable Webhook URL, add header:  
`x-webhook-secret: YOUR_WEBHOOK_SECRET`

---

## Tradovate App ID

1. Log into [Tradovate](https://trader.tradovate.com)
2. Go to Account → API Access → Create Application
3. Copy the App ID into your `.env`

---

## Risk Controls (double-layered)

| Layer | Where | What it does |
|-------|-------|-------------|
| Pine Script | TradingView | Filters FVG + OTE conditions, session hours, no-trade if daily loss hit |
| Server | Railway | Re-validates R:R, enforces daily loss limit, rejects malformed signals |

---

## Safety Checklist Before Going Live

- [ ] Run in `TRADOVATE_LIVE=false` (demo) for at least 2 weeks
- [ ] Verify orders appear correctly in Tradovate sim account
- [ ] Confirm SL and TP brackets are attaching to orders
- [ ] Test the `/webhook` endpoint manually with `curl`
- [ ] Set `WEBHOOK_SECRET` to a strong random string
- [ ] Start with MNQ (micro) not NQ when going live

---

## Manual Test (curl)

```bash
curl -X POST https://YOUR-APP.railway.app/webhook \
  -H "Content-Type: application/json" \
  -H "x-webhook-secret: YOUR_SECRET" \
  -d '{
    "action": "buy",
    "symbol": "MNQH5",
    "quantity": 1,
    "entry_price": 21500.0,
    "stop_loss": 21498.0,
    "take_profit": 21506.0
  }'
```
