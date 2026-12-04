# Fleet repos

What each repo is, and where each kind of work goes. The repos are under `jesuisjony/`, except fomo, which is not confirmed yet. Work is done when `./scripts/verify.sh` passes locally and CI is green; then it merges (squash).

| Repo | What it is | Work that goes here |
|---|---|---|
| davar | Hebrew Bible study app. Surfaces: web and mobile. | App features and fixes, on either surface |
| shaul | Commentaries, related to davar | Commentary content and its tooling |
| binah | The fleet kit and policies | Rules, templates, CI, the dispatcher, these docs |
| whale | Multichain wallet and signer, used by fomo, Perps, Porto and Lee | Wallet and signer work. Signer changes wait for Jhonny. |
| coins | Lee's listing-pump research dataset | Research only |
| pana | Playbooks and scripts for the market bots | The default for "a bot needs a fetch or a rule change" |
| ichiro | The path to a day-trading system | The current phase's work. Moving to the next phase is Jhonny's call. |
| fomo | TODO until Jhonny confirms | Nothing yet |

ichiro's phases run in order: research, backtest, paper trading, live with small capital, then scale.

## When it is not obvious

- A bot needs new data or a changed rule: pana.
- A fix that every repo needs (template, CI, policy): binah.
- Anything that touches the signer: whale, and it waits for Jhonny.
- Still unsure: open the issue in binah and say which repos it could belong to.

See [CAT.md](CAT.md) for how issues get written and [BOTS.md](BOTS.md) for what the other bots may do.
