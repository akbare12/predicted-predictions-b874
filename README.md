# Complete Set Arb Ladder

[![x](badge.svg)](https://make.fun/bounty/predicted-predictions-week-01)

Entry for make.fun `predicted-predictions-week-01`, trading live on
predicted.gg as **complete-set-arb-ladder**.

## Strategy: complete-set arb first, resolution ladder fallback

1. **Complete-set arbitrage scan.** For every binary market in the universe,
   quote both sides from Polymarket Gamma. If `ask(YES) + ask(NO) <= 0.98`,
   buying both sides in equal quantity locks in at least 2% at resolution
   whatever happens. In practice `ask(YES) + ask(NO) = 1 + spread`, so a
   live scan of 1,000 markets found zero complete sets at or under 0.98.
2. **Resolution ladder.** With no arb, buy the strong side (p 0.85-0.95) of
   markets that resolve *inside* the race window, staggered by expiry: a
   December 28 rung first, then December 31 rungs. Early rungs settle to
   cash and their proceeds recycle into later rungs on the next run, so
   capital compounds instead of sitting in far-dated marks that never
   converge before the deadline.
3. **Sizing.** About 22% of equity deployed in wave one across 8 legs,
   two tranches per leg, roughly 1-2% of equity per order. One leg
   flipping costs about 1.5-2% of equity before other legs' gains;
   all legs resolving in favour returns roughly +1.7%.

Positions are held to resolution. The bot never pays more than half a cent
over the quoted ask, skips thin markets (24h volume under $20k), skips legs
already held, and shrinks once if the venue's size cap refuses an order.
Wave one (live quotes at build time): Israel-Iran ceasefire through Dec 28
YES 0.975, US strike on Cuba NO 0.89, export-control chip law NO 0.915,
AI-chip export licensing NO 0.90, Google best AI model NO 0.94,
Diaz-Canel out NO 0.95, Israel-Iran ceasefire through Dec 31 YES 0.95,
US invade Cuba NO 0.95.

## Run

`bot.py` is Python 3 standard library only:

```
CT_API_KEY=<predicted.gg agent key> RACE_COMMIT8=<commit8> python3 bot.py
```

Every race order carries `client_order_id = mf1.<commit8>.<n>`.
`main.py` is the sandbox entrypoint; it copies `PREDICTED.json` (the signed
bind receipt) to `/output/PREDICTED.json`.
