# PHD Gatlin

**Experts at home, on your own computer.** Load belts of expert "cartridges" (health navigation, tenant rights, scam defense, pet care, budgets, parenting and more) and ask your question. PHD Gatlin sends it to the right expert and answers with a local AI model. Nothing leaves your machine. Free and open source.

> **Status: in development. Not released yet.** This repository is being built in the open. The first release will be a Windows installer for one PC, plus a PHD tab for existing Pin 0 installs.

## How it works
- **Cartridge:** one expert brief (`pin0-pack/2`): what the expert knows, its sources, warning signs and who to refer you to. Build your own with the [Universal Brief Builder](https://indicaindependent.github.io/brief-builder/).
- **Belt:** 14 cartridges linked together. Each file is checked against its fingerprint before it loads.
- **Linkless feed:** you just ask; the router picks the expert (an embedding shortlist plus one check by the model).
- **Volley:** when a question needs two experts, both answer, side by side.
- **SMART TTL:** every brief is refreshed at least every 30 days. An expired brief **still answers**, with a note to connect to the internet so PHD Gatlin can refresh it; when online, it refreshes itself on start.
- **Safety:** experts explain, help you prepare and tell you who to see. They never diagnose or prescribe. Warning signs put a referral first, and crisis words always bring the 988 line (US).

## Built so far
| Part | State | Tests |
| --- | --- | --- |
| Expert router and answers (`harness/phd_host.py`) | working against stub models | `python3 tests/run_host_offline.py` |
| Cartridge and belt format | done, in [brief-builder](https://github.com/indicaindependent/brief-builder) | JSON Schema + 7 tests there |
| Web app, document studio, Windows installer, PHD tab for Pin 0 | next | |
| The four belts (56 experts) | being written | |

PHD Gatlin is built from [Pin 0](https://github.com/indicaindependent/pin0)'s design, without the app builder. Existing Pin 0 chamber packs load unchanged.

## License
Code: Apache-2.0 ([LICENSE](LICENSE)). Expert belts: CC BY 4.0 (published with each belt).

Indica Independent Media.
