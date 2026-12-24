# cryptobot

Bot de trading crypto basé sur [Freqtrade](https://www.freqtrade.io) (Python, Docker), en **paper trading** (`dry_run`) par défaut : aucun ordre réel n'est passé. Il peut aussi trader en réel via l'API de Revolut X, voir « Trading réel ».

Stratégies (`user_data/strategies/`) :

| Stratégie | Rôle |
|---|---|
| `IchimokuTrendStrategy` | **Stratégie par défaut du bot.** BTC/USDT seul, 4h, Ichimoku ≥ 4/5 + tendance journalière (clôture 1d > EMA21 1d), sortie sous l'EMA20 4h, mise 100 USDT, 1 entrée max toutes les 6h |
| `IchimokuStrongStrategy` | Ancien défaut : Ichimoku + filtre EMA200, mise 50 ou 100 USDT selon la force du signal, sortie sous le nuage. Perdante en 2025 (-3,4 %) |
| `IchimokuStrategy` | Ichimoku uniquement (aucun autre indicateur), long spot, timeframe 1d, BTC + ETH |
| `IchimokuDcaStrategy` | `IchimokuStrategy` + DCA sur baisse de 5 %. Moins bon que sans DCA, gardée pour référence |
| `PlaygroundStrategy` | Stratégie configurable par fichiers de scénario (`user_data/scenarios/`), voir « Playground » |
| `ResearchStrategy` | Banc d'essai (10 variantes d'indicateurs), utilisé par `scripts/sweep.sh`. Pas pour le live |
| `LamboStrategy` | Scores long/short vectorisés (MACD, RSI, Ichimoku, Bollinger, ADX, patterns de chandeliers...), stop-loss et take-profit en ATR. Non rentable, gardée pour référence |
| `CyberbotStrategy` | Benchmark : croisement EMA 4/9/20 |
| `MeanReversionStrategy` | Benchmark : retour à la moyenne Bollinger/RSI |

L'ancien moteur JavaScript a été supprimé (il reste dans l'historique git, avant le commit de migration). Il contenait de nombreux bugs, voir plus bas.

## IchimokuTrendStrategy (défaut)

Wallet 100 USDT, BTC/USDT uniquement, timeframe 4h, long spot.

- **Entrée** sur la bougie où Ichimoku devient fort (≥ 4 confirmations sur 5 et prix au-dessus du nuage), **seulement si la dernière bougie journalière clôturée est au-dessus de son EMA21** (filtre de régime : le bot reste en cash quand la tendance de fond est baissière). Mise 100 USDT.
- **Sortie** : clôture 4h sous l'EMA20. Stop dur -8 %. Au plus 1 nouvelle entrée toutes les 6h.
- Remplace l'EMA200 4h (redondante avec le filtre journalier) et la sortie sous le nuage (trop lente : rend une grosse partie des gains avant de sortir).

Backtests Freqtrade, frais 0,1 %, wallet 100 USDT, 1 trade max, chaque année backtestée séparément :

| Année | Marché BTC | `IchimokuTrendStrategy` | Trades | Profit factor | Drawdown | Ancien défaut `IchimokuStrongStrategy` |
|---|---|---|---|---|---|---|
| **2025** | -6,4 % | **+8,4 %** | 35 | 1,28 | 13,2 % | -3,4 % |
| **2026** (→ 9 déc.) | -45,1 % | **+27,3 %** | 23 | 2,98 | 4,4 % | +9,8 % |
| 2025 → 2026 d'un bloc | -48,6 % | **+35,7 %** | 58 | 1,82 | 13,2 % | +6,4 % |
| 2024 | +121,7 % | +38,9 % | 32 | 2,50 | 10,7 % | +44,3 % |
| 2023 | +156,0 % | +24,8 % | 32 | 1,67 | 17,4 % | +34,5 % |
| 2022 | -64,7 % | +6,0 % | 12 | 1,62 | 5,3 % | -10,7 % |
| 2021 | +59,9 % | +39,0 % | 29 | 1,73 | 14,5 % | +24,7 % |
| 2020 | +305,2 % | +71,7 % | 34 | 3,39 | 13,9 % | +131,5 % |
| 2019 | +95,6 % | +56,5 % | 19 | 3,16 | 8,8 % | +72,3 % |
| 2018 | -72,5 % | +3,2 % | 15 | 1,17 | 8,0 % | -16,7 % |

Positive les 9 années, y compris les trois marchés baissiers (2018, 2022, 2026) et 2025 en range. En contrepartie, elle gagne moins que l'ancienne stratégie en fort marché haussier (2019, 2020, 2023, 2024) : la sortie EMA20 coupe plus tôt les grandes tendances. `lookahead-analysis` : aucun biais. `recursive-analysis` : indicateurs stables dès 100 bougies de warmup.

### Comment elle a été choisie

Un simulateur vectorisé (`scripts/research/sim.py`, calé sur Freqtrade : mêmes trades et même profit à 0,2 point près sur l'ancien défaut) a testé environ 100 000 combinaisons sur BTC 2018 → 2026 : familles Ichimoku (3 réglages), Donchian, Supertrend, croisements d'EMA, MACD, RSI dip ; timeframes 4h, 8h, 12h, 1d ; filtres EMA, pente d'EMA, ADX, DI, RSI, volume, tendance journalière ; sorties nuage, Kijun, croisement Tenkan/Kijun, Supertrend, EMA, chandelier ATR, Donchian, trailing ; stops 5 à 20 %.

- **Le filtre de tendance journalière est le levier principal** : sans lui, la médiane 2025 de toutes les variantes Ichimoku 4h est à -4,9 % ; avec (EMA21/EMA30/SMA50 journalière), elle passe à +8 à +10 %.
- **La sortie sous l'EMA20 4h** (au lieu du bas du nuage) coupe les pertes plus vite et protège les marchés baissiers.
- ADX, DI, EMA200, MACD, RSI et volume n'apportent rien de robuste une fois le filtre journalier en place. Le stop (5 à 20 %) ne change presque rien : la sortie EMA20 se déclenche avant.
- 4h reste le meilleur timeframe ; 8h, 12h et 1d donnent trop peu de trades.

Contre le surapprentissage :

- Le choix ne s'est pas fait sur le meilleur point mais sur un **plateau** : toutes les variantes voisines (EMA journalière 14 à 40, EMA de sortie 15 à 50) sont positives en 2025 et en 2026 (2025 : +6 à +19 %, 2026 : +17 à +30 %).
- Critère : positive sur chaque année 2018 → 2026, pas seulement sur 2025-2026.
- **Test sur ETH**, jamais utilisé pour le choix : mêmes réglages, +33,7 % en 2025, +2,4 % en 2026, positive 8 années sur 9 (2023 : -21 %).

Limites :

- 58 trades sur 2025-2026 : mieux que l'ancien défaut (29), mais l'échantillon reste petit. Des dizaines de milliers de variantes ont été regardées sur les mêmes données : même avec la validation par plateau, par année et sur ETH, le résultat futur sera probablement moins bon que le backtest.
- Le drawdown peut atteindre 17 % sur une année (2023, marché haussier très haché).
- En fort marché haussier, garder du BTC rapporte beaucoup plus. La stratégie sert surtout à rester en cash pendant les baisses.

Relancer la recherche (sorties dans `user_data/research/`, ignoré par git) :

```bash
research() { docker compose run --rm -v "$PWD/scripts/research:/research" --entrypoint python freqtrade "$@"; }
mkdir -p user_data/research
research /research/search.py 60000 7 /freqtrade/user_data/research/random.jsonl   # tirage aléatoire de 60 000 configs
research /research/grid.py /freqtrade/user_data/research/grid.jsonl               # grille autour de la stratégie retenue
python3 scripts/research/analyze.py user_data/research/random.jsonl worst 30   # classement (positif 2025 et 2026, robuste 2018-2024)
```

## IchimokuStrongStrategy (ancien défaut)

Wallet 100 USDT, BTC/USDT uniquement, timeframe 4h, long spot.

- **Force du signal** : nombre de confirmations Ichimoku vraies sur 5 (prix au-dessus du nuage, Tenkan > Kijun, prix > Kijun, nuage futur haussier, Chikou).
- **Entrée** sur la bougie où le signal devient fort (score ≥ 4 et prix au-dessus du nuage), **seulement si le prix est au-dessus de l'EMA200** : 100 USDT si 5/5, 50 USDT si 4/5.
- **Sortie** : clôture sous le bas du nuage. Stop dur -8 %. Au plus 1 nouvelle entrée toutes les 6h.
- Le bot décide à la clôture de chaque bougie 4h (boucle interne de Freqtrade, pas besoin de cron).

Frais 0,1 %, wallet 100 USDT, 1 trade ouvert max :

| Période | Trades | Solde final | Profit factor | Drawdown | Marché BTC |
|---|---|---|---|---|---|
| 2025-01 → 2026-11 | 29 | 106,4 USDT (+6,4 %) | 1,21 | 10,2 % | -31,9 % |
| 2021-04 → 2024-12 (non regardée pendant la recherche) | 57 | 178,9 USDT (+78,9 %) | 2,10 | 17,5 % | +53,5 % |

`lookahead-analysis` : aucun biais. `recursive-analysis` : EMA200 stable avec 600 bougies de warmup (dérive 1,3 % à 250 bougies, corrigée).

### Comment elle a été choisie

`scripts/sweep.sh 20250101- 1h 4h 1d` compare 10 familles d'indicateurs sur BTC (tout le wallet par trade, frais 0,1 %, 2025-01 → 2026-11) :

- **1h** : tout perd (-26 % à -55 %), sauf RSI dip (+12 %, 18 trades). Les frais et les faux signaux dominent.
- **1d** : rien de fiable (1 à 15 trades, -32 % à +6,6 %).
- **4h** : seule **Ichimoku + EMA200** est nettement positive (+25,9 %, 28 trades, DD 12,8 %). Supertrend + EMA200 (-10,9 %), MACD + EMA200 (-25,9 %) et toutes les variantes sans EMA200 (-16 % à -34 %) perdent ; RSI dip fait +8,5 % mais sur 4 trades.

Validation 4h sur 2021-03 → 2024-12 (BTC +99,7 % sur la période) : Ichimoku + EMA200 +61,8 %, Supertrend + EMA200 +137 %, MACD + EMA200 +110 %, RSI dip +5,3 %. Ichimoku + EMA200 est la seule positive sur les deux périodes ; Supertrend et MACD gagnent en marché haussier mais perdent en 2025-2026.

Limites :

- **Petit échantillon** (29 trades sur 2025-2026). Le meilleur de 10 variantes × 3 timeframes a été retenu : même revalidé sur une autre période, le résultat 2025-2026 est probablement optimiste.
- **La taille selon la force n'est pas prédictive** : en 2025-2026 les trades à 50 USDT gagnent et ceux à 100 USDT perdent, en 2021-2024 c'est l'inverse. Le découpage 50/100 réduit surtout l'exposition, il ne sélectionne pas les meilleurs trades.
- En marché haussier, la comparaison avec « garder du BTC » dépend du point de départ : +78,9 % contre +53,5 % en démarrant en avril 2021, alors que le BTC fait +99,7 % depuis mars 2021. Elle protège surtout en marché baissier.

## Playground : tester des scénarios

`PlaygroundStrategy` est pilotée par des fichiers JSON dans `user_data/scenarios/`. Chaque filtre (Ichimoku, EMA, tendance journalière, MACD, RSI, ADX, Supertrend, volume), chaque règle de sortie, la taille des mises, le cooldown, le timeframe, le stop, le take-profit et le trailing se règlent sans toucher au code. Le scénario `baseline` reproduit exactement `IchimokuStrongStrategy` (vérifié par backtest et par test unitaire), `ichimoku_daily_trend` reproduit `IchimokuTrendStrategy` (vérifié par backtest).

```bash
scripts/compare.sh                                   # tous les scénarios, 2025-01 → aujourd'hui
scripts/compare.sh 20210301-20241231                 # autre période
scripts/compare.sh 20250101- baseline ichimoku_adx   # seulement certains scénarios
scripts/backtest.sh ichimoku_adx 20250101-           # rapport Freqtrade complet d'un scénario
scripts/dry-run.sh ichimoku_adx                      # faire tourner le bot dry-run sur un scénario
scripts/dry-run.sh --default                         # revenir à IchimokuTrendStrategy
```

Créer un scénario : copier un fichier et changer ce qui vous intéresse. Tout ce qui est omis reprend la valeur par défaut :

```json
{
  "timeframe": "4h",
  "stoploss": -0.08,
  "minimal_roi": {"0": 0.15},
  "scenario": {
    "description": "Ce que teste ce scénario",
    "entry": {
      "ichimoku_min_strength": 4,
      "require_above_cloud": true,
      "ema_trend": 200,
      "macd": "none",
      "rsi_min": 0, "rsi_max": 100,
      "rsi_cross_above": 0,
      "adx_min": 0,
      "supertrend": false,
      "volume_above_avg": false,
      "trigger": "fresh_ichimoku"
    },
    "exit": {"rules": ["below_cloud"], "rsi_above": 75},
    "sizing": {"mode": "strength", "full": 100, "half": 50},
    "cooldown_hours": 6
  }
}
```

| Clé | Valeurs |
|---|---|
| `entry.ichimoku_min_strength` | 0 à 5 confirmations Ichimoku (0 = Ichimoku désactivé) |
| `entry.ema_trend` | période de l'EMA au-dessus de laquelle le prix doit être (0 = désactivé) |
| `entry.macd` | `none`, `bullish` (MACD > signal), `cross` (croisement haussier sur la bougie) |
| `entry.rsi_min` / `rsi_max` | plage de RSI autorisée |
| `entry.rsi_cross_above` | RSI qui croise ce niveau à la hausse (0 = désactivé) |
| `entry.adx_min` | force de tendance minimale (0 = désactivé) |
| `entry.daily_ema` | dernière bougie journalière clôturée au-dessus de son EMA(n) (0 = désactivé) |
| `entry.trigger` | `fresh_ichimoku` (1re bougie où Ichimoku devient fort), `fresh` (1re bougie où tous les filtres sont vrais), `any` (chaque bougie) |
| `exit.rules` | une ou plusieurs de : `below_cloud`, `below_kijun`, `tk_cross_down`, `macd_cross_down`, `rsi_above`, `supertrend_down`, `below_ema`, `below_exit_ema` |
| `exit.ema` | période de l'EMA de `below_exit_ema` (clôture sous l'EMA(n) du timeframe de la stratégie) |
| `sizing.mode` | `strength` (50 si Ichimoku 4/5, 100 si 5/5) ou `fixed` (toujours `full`) |
| `cooldown_hours` | délai minimal entre deux entrées (0 = aucun) |
| `timeframe`, `stoploss`, `minimal_roi`, `trailing_stop*` | clés Freqtrade standard |

Résultats des scénarios fournis (BTC, wallet 100, frais 0,1 %), triés par profit 2025-2026 :

| Scénario | 2025-01 → 2026-11 | Profit factor | Drawdown | 2021-03 → 2024-12 |
|---|---|---|---|---|
| `ichimoku_daily_trend` (= `IchimokuTrendStrategy`, 2025-01 → 2026-12) | +35,7 % | 1,82 | 13,2 % | voir tableau par année plus haut |
| `ichimoku_adx_5of5` (ADX ≥ 20 et 5/5) | +31,2 % | 2,17 | 11,6 % | +140,7 % |
| `ichimoku_fixed_size` (toujours 100) | +25,7 % | 1,59 | 12,8 % | +53,9 % |
| `ichimoku_adx` (ADX ≥ 20) | +23,6 % | 2,78 | 2,8 % | +87,0 % |
| `ichimoku_5of5` | +14,0 % | 1,32 | 16,6 % | +124,3 % |
| `ichimoku_supertrend` | +9,5 % | 1,35 | 10,2 % | +82,5 % |
| `baseline` | +6,4 % | 1,21 | 10,2 % | +78,9 % |
| `ichimoku_macd`, `ichimoku_rsi`, `ichimoku_volume`, `ichimoku_trailing` | -5 % à 0 % | < 1 | | |
| `ichimoku_no_ema`, `supertrend_ema200`, `macd_ema200`, `baseline_1h` | -17 % à -26 % | < 1 | | |

Marché BTC : -31,9 % sur 2025-2026, +53,5 % sur 2021-04 → 2024-12.

- **Le filtre ADX est l'ajout le plus utile** : il améliore les deux périodes et divise le drawdown par 2 à 4 (10,2 % → 2,8 % puis 17,5 % → 7,5 %). Avec seulement 15 à 18 trades sur 2025-2026, c'est encourageant mais pas une preuve.
- **MACD, RSI et volume en filtre d'entrée dégradent les résultats** : ils retardent l'entrée ou coupent les meilleurs départs de tendance.
- Retirer l'EMA200 ou passer en 1h fait perdre, ce qui confirme la recherche précédente.
- Plus on teste de scénarios sur la même période, plus le meilleur a de chances d'être un coup de chance : toujours revalider sur une autre période (`scripts/compare.sh 20210301-20241231 ...`).

## IchimokuStrategy

Entrée (long uniquement) quand **les cinq confirmations deviennent vraies ensemble** : prix au-dessus du nuage, Tenkan > Kijun, prix > Kijun, nuage futur haussier (Senkou A > Senkou B), Chikou au-dessus du prix d'il y a 26 bougies. Sortie quand le prix clôture sous la Kijun. Stop dur à -8 %, pas de levier. **Maximum 1 nouvelle position par jour (UTC), toutes paires confondues** (`max_entries_per_day`, appliqué dans `confirm_trade_entry`) ; si BTC et ETH signalent le même jour, BTC/USDT passe en premier. Un seul timeframe : 1d.

Sans lookahead : nuage décalé de 26 bougies, nuage futur non décalé, Chikou comparé au passé (jamais de décalage vers l'arrière). `lookahead-analysis` : aucun biais. Aucun paramètre optimisé (réglages classiques 9/26/52), donc pas de surapprentissage par hyperopt.

Frais 0,1 %, BTC/USDT + ETH/USDT, protections actives, 100 USDT de départ, 2 trades simultanés (pour reproduire, surcharger `pair_whitelist` et `max_open_trades` : la config par défaut est maintenant BTC seul, 1 trade) :

| Timeframe | Période | Trades | Profit | Marché | Profit factor | Drawdown |
|---|---|---|---|---|---|---|
| 1d, 1 entrée/jour (défaut) | 2021-03 → 2024-11 | 34 | +58,7 % | +33,7 % | 1,83 | 17,7 % |
| 1d, 1 entrée/jour (défaut) | 2024-11 → 2026-11 | 18 | +13,2 % | -37,6 % | 1,39 | 14,3 % |
| 1d, sans plafond | 2021-03 → 2024-11 | 38 | +48,1 % | +33,7 % | 1,62 | 19,7 % |
| 1d, sans plafond | 2024-11 → 2026-11 | 19 | +22,0 % | -37,6 % | 1,63 | 14,2 % |
| 4h | 2021-03 → 2024-11 | 258 | +140,4 % | +107,3 % | 1,48 | 27,1 % |
| 4h | 2024-11 → 2026-11 | 143 | -26,7 % | -36,1 % | 0,71 | 37,2 % |
| 1h | 2024-11 → 2026-11 | 594 | -50,4 % | -36,2 % | 0,71 | 55,9 % |

À retenir :

- C'est du suivi de tendance : environ 35 % de trades gagnants, quelques gros gains qui paient les petites pertes. Il reste en cash en marché baissier, d'où le +22 % pendant que le marché perd 37 %.
- Le 1d est cohérent sur deux périodes disjointes (profit factor 1,6 les deux fois). Le 4h perd depuis 2024 et le 1h perd les frais : timeframe 1d retenu.
- **Échantillon faible** : 19 à 38 trades par période. Le choix du 1d s'est fait après avoir vu les chiffres 2024-2026 (biais de sélection), même si 2021-2024 n'avait pas été regardé avant. Ce n'est pas une preuve d'avantage statistique.
- Avec 1 bougie par jour, un dry-run de 1 à 3 mois ne produira que quelques trades : il valide la plomberie (ordres, logs, sauvegardes), pas la rentabilité.

## Résultats de validation de Lambo

Fenêtre : 2 ans de données Binance (BTC/USDT, ETH/USDT, 5m), frais 0,1 %. Hyperopt (150 époques) sur 2024-11 → 2026-03, validation sur 2026-04 → 2026-11 (données jamais vues, marché à -10,4 %).

| Stratégie | Profit hors échantillon | Profit factor | Drawdown |
|---|---|---|---|
| `LamboStrategy` (paramètres optimisés) | -9,1 % (92 trades) | 0,60 | 9,1 % |
| `MeanReversionStrategy` | -53,4 % | 0,63 | 54,6 % |
| `CyberbotStrategy` | -91,4 % | 0,30 | 91,5 % |

- **Aucune stratégie n'a d'avantage démontré.** Lambo perd moins que les benchmarks et à peine moins que le marché, mais reste négative : elle ne doit **pas** passer en réel.
- Meilleure époque de l'hyperopt : +5,2 % seulement en apprentissage, puis -9,1 % hors échantillon : signe de surapprentissage.
- Aucun biais détecté : `lookahead-analysis` sur les trois stratégies, `recursive-analysis` sur Lambo (stable dès 400 bougies de warmup). Les mauvais résultats sont réels, pas un artefact.
- Les paramètres retenus sont dans `user_data/strategies/LamboStrategy.json`.
- Pistes : timeframe 1h (moins de frais relatifs), réduire le nombre de signaux corrélés, filtre de régime de marché (ADX/tendance 1h), plus de paires.

## Prérequis

Docker (avec Compose). Rien d'autre : Freqtrade et TA-Lib sont dans l'image.

## Démarrage rapide

```bash
cp .env.example .env            # secrets (facultatif en dry-run)
docker compose up -d            # lance IchimokuTrendStrategy en dry-run (BTC, 4h)
# autre stratégie : STRATEGY=LamboStrategy docker compose up -d
docker compose logs -f freqtrade
```

FreqUI (interface web) : renseigner `FREQTRADE__API_SERVER__*` dans `.env`, puis ouvrir http://127.0.0.1:8080. Le port n'est lié qu'à `localhost`.

## Trading réel

`scripts/live.sh` fait passer les ordres sur **Revolut X** (`revolutx`), paire **BTC/EUR**, avec la même stratégie. Le mode est enregistré dans `.env` (`TRADING_MODE`), chaque mode a sa config (`user_data/config.<mode>.json`) et sa base de trades.

| Mode | Ordres | Argent |
|---|---|---|
| `dryrun` (défaut) | simulés en local, prix Binance BTC/USDT | aucun |
| `live` | envoyés à l'API Revolut X | **réel** |

Pas de compte démo trouvé chez Revolut X : tous les ordres partent sur le compte réel, y compris celui de `test-order` (placé trop bas pour être exécuté).

1. `scripts/live.sh keygen` crée la paire de clés, range la clé privée dans `.env` et affiche la clé publique.
2. Dans l'application web [Revolut X](https://exchange.revolut.com), créer une clé API avec cette clé publique, puis mettre la clé API obtenue dans `.env` (`FREQTRADE__EXCHANGE__KEY`). Si l'interface le propose : aucun droit de retrait, restriction à l'IP de la machine.
3. Avoir environ 101 EUR sur Revolut X (100 pour le trade, le reste pour les frais).
4. Vérifier, puis lancer :

```bash
scripts/live.sh check        # lecture seule : clé, solde, frais réels du compte, marché
scripts/live.sh test-order   # ordre d'achat de 5 EUR à -20 % du marché, puis annulation : rien n'est acheté
scripts/live.sh live         # argent réel, demande une confirmation écrite
scripts/live.sh off          # retour en dry-run, prévient s'il reste un trade ouvert
```

Garde-fous : 100 EUR maximum utilisés par le bot (`available_capital`), 1 trade à la fois, pas d'achat manuel depuis FreqUI, changement de scénario bloqué en réel.

**Limites à connaître :**

- **Le stop-loss -8 % est géré par le bot, pas par l'exchange** (non supporté par le connecteur). Bot arrêté, machine éteinte ou réseau coupé : plus aucune protection sur le trade ouvert. Le faire tourner sur un VPS, avec les notifications Telegram.
- Freqtrade ne supporte pas officiellement Revolut X (connecteur ccxt). `createMarketOrder` est activé à la main dans `config.live.json`, le stop-loss en a besoin.
- **Chaque vente de BTC contre des euros est une cession imposable** à déclarer (formulaire 2086), soit 20 à 40 par an avec cette stratégie. BTC/USDC l'éviterait, mais son carnet est peu profond sur Revolut X : écart achat/vente de 0,1 à 0,2 % en décembre 2026, contre 0,01 à 0,03 % sur BTC/EUR.
- **La stratégie a été choisie sur BTC/USDT, pas sur BTC/EUR.** Le taux EUR/USD décale les signaux. Backtests Freqtrade sur les deux paires (données Binance, 0,09 % par ordre, wallet 100, chaque année séparément) :

| Période | BTC/EUR | Drawdown | Trades | BTC/USDT | Marché BTC/EUR |
|---|---|---|---|---|---|
| 2020 (mars →) | +70,1 % | 9,3 % | 30 | +54,1 % | +204,0 % |
| 2021 | +47,6 % | 14,7 % | 25 | +39,6 % | +72,5 % |
| 2022 | -0,1 % | 11,5 % | 18 | +6,3 % | -62,6 % |
| 2023 | +15,9 % | 20,2 % | 37 | +25,4 % | +149,8 % |
| 2024 | +40,7 % | 11,3 % | 41 | +39,5 % | +135,0 % |
| 2025 | +7,5 % | 10,8 % | 24 | +9,2 % | -17,6 % |
| 2026 (→ 23 déc.) | +16,9 % | 9,5 % | 25 | +27,8 % | -40,8 % |
| **2025 → 2026 d'un bloc** | **+24,4 %** | 10,8 % | 49 | +37,0 % | -51,3 % |

Le dry-run reste sur BTC/USDT Binance : ses trades ne seront pas exactement ceux du mode réel.

**Les frais décident de la rentabilité.** `IchimokuTrendStrategy`, 2025-01 → 2026-12, BTC/USDT, 58 trades, même backtest avec d'autres frais par ordre :

| Frais par ordre | Profit | Profit factor | Drawdown | Correspond à |
|---|---|---|---|---|
| 0 % | +47,5 % | 2,31 | 11,6 % | Revolut X maker |
| 0,09 % | +37,0 % | 1,87 | 13,0 % | Revolut X taker |
| 0,10 % | +35,7 % | 1,82 | 13,2 % | backtests de ce README |
| 0,20 % | +23,7 % | 1,47 | 14,9 % | OKX EU maker |
| 0,35 % | +4,6 % | 1,08 | 17,4 % | OKX EU taker |
| 0,50 % | -12,4 % | 0,81 | 23,2 % | Degiro, hors spread |
| 1,00 % | -50,8 % | 0,38 | 54,2 % | eToro |

Frais Revolut X relevés dans la presse en décembre 2026 : `scripts/live.sh check` affiche ceux du compte. Binance est exclu : pas d'agrément MiCA, trading spot coupé dans l'UE depuis le 1er juillet 2026 et comptes français fermés le 31 décembre 2026 (d'après la presse).

## Backtest et optimisation

Toutes les commandes passent par l'image Docker :

```bash
FT="docker compose run --rm freqtrade"
CFG="--config /freqtrade/user_data/config.json"

# 1. Données (deux paires ; 1d/4h pour Ichimoku, 5m/1h pour Lambo)
$FT download-data $CFG --pairs BTC/USDT ETH/USDT --timeframes 5m 1h 4h 1d --timerange 20210101-

# Ichimoku (timeframe 1d par défaut dans la stratégie)
$FT backtesting $CFG --strategy IchimokuStrategy --timeframe 1d --timerange 20210301- --fee 0.001 --enable-protections

# 2. Backtest comparatif (frais Binance 0,1 %, protections actives)
$FT backtesting $CFG --strategy-list LamboStrategy CyberbotStrategy MeanReversionStrategy \
  --timeframe 5m --timerange 20241120- --fee 0.001 --enable-protections

# 3. Détection de biais
$FT lookahead-analysis $CFG --strategy LamboStrategy --timeframe 5m --timerange 20250101-20250401 \
  --minimum-trade-amount 10 --targeted-trade-amount 20
$FT recursive-analysis $CFG --strategy LamboStrategy --timeframe 5m --timerange 20250101-20250301 \
  --startup-candle 100 200 400 800

# 4. Hyperopt sur la période d'apprentissage uniquement
$FT hyperopt $CFG --strategy LamboStrategy --timeframe 5m --timerange 20241120-20260401 \
  --fee 0.001 --spaces buy sell --hyperopt-loss SharpeHyperOptLossDaily --epochs 150 -j 8 --min-trades 30

# 5. Validation hors échantillon (données jamais vues par l'hyperopt)
$FT backtesting $CFG --strategy LamboStrategy --timeframe 5m --timerange 20260401- \
  --fee 0.001 --enable-protections
```

Conseils de performance : ne pas activer `--enable-protections` pendant l'hyperopt (jusqu'à 10x plus lent), limiter `-j` à 8 (chaque worker garde une copie des données en RAM).

Tests unitaires du calcul de score :

```bash
docker compose run --rm tests
```

## Déploiement (Raspberry Pi ou VPS)

```bash
git clone <repo> && cd cryptobot
bash deploy/setup-host.sh     # NTP, Docker, pare-feu SSH seul, Tailscale, rotation des logs, sauvegarde quotidienne
cp .env.example .env && nano .env
docker compose up -d
```

- **Raspberry Pi 4/5, 4 Go ou plus** : suffisant pour le dry-run en 5m. Utiliser un SSD USB plutôt qu'une carte SD (l'usure corrompt SQLite). Lancer l'hyperopt sur un autre poste, pas sur le Pi.
- **VPS** (4-6 EUR/mois) : IP fixe, nécessaire pour restreindre la clé API à une IP. Préférable avant de passer en réel.
- FreqUI via Tailscale (`sudo tailscale serve --bg 8080`), jamais exposé sur Internet.
- Notifications Telegram : renseigner `FREQTRADE__TELEGRAM__*` dans `.env`.
- Redémarrage automatique : `restart: unless-stopped`. Sauvegarde sqlite quotidienne dans `user_data/backups/` (14 copies).

## Risques

- **Financier** : environ 40 signaux corrélés, donc fort risque de surapprentissage. Les frais mangent les gains en 5m. Le backtest ne reflète jamais exactement le réel (slippage, latence). Le dry-run ne valide ni la liquidité ni la psychologie.
- **Sécurité** : clé API sans droit de retrait et restreinte à une IP si l'exchange le propose ; clé privée uniquement dans `.env`. Aucun secret dans git. FreqUI protégé par mot de passe.
- **Technique** : panne de l'exchange, rate limits, coupure réseau ou électrique, horloge désynchronisée.
- **Réglementaire / fiscal (France)** : utiliser un exchange agréé MiCA (Binance ne l'est pas, voir « Trading réel »). Margin et futures peuvent être restreints pour les particuliers UE. Plus-values à 30 % (flat tax) lors des cessions vers l'euro, déclaration du compte étranger (3916-bis) et des plus-values (2086). Non concerné en dry-run.
- **Passage en réel** : uniquement après 1 à 3 mois de dry-run cohérent avec le backtest, avec une petite allocation.

## Bugs de l'ancien moteur JS (corrigés ou supprimés dans le portage)

- Stop-loss jamais déclenché, 4 stratégies sur 5 qui plantaient (interface `long()/short()` absente).
- Signaux inversés ou toujours vrais : PSAR, ROC, Ichimoku (OU au lieu de ET), `hammer`/`invertedHammer` toujours truthy, `morningDojiStar` jamais stocké.
- Arguments `low`/`close` inversés dans ADX et MFI.
- Frais multipliés par le prix, frais nuls en vente spot, PnL short incohérent.
- `trade.js` ne passait aucun ordre.
