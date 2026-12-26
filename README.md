# PHD Gatlin

**Experts at home, on your own computer.** Load belts of expert "cartridges" (health navigation, tenant rights, scam defense, pet care, budgets, parenting and more) and ask your question. PHD Gatlin sends it to the right expert and answers with a local AI model. Nothing leaves your machine. Free and open source.

> **Status: in development. Not released yet.** This repository is being built in the open. The first release will be a Windows installer for one PC, plus a PHD tab for existing Pin 0 installs.

<img src="docs/assets/phd-gatlin-app.png" alt="PHD Gatlin: a belt of 14 experts across the top with freshness labels, the drum of experts by stack on the left, the chat in the middle, notes and documents on the right" width="1440">

<img src="docs/assets/phd-setup-wizard.png" alt="The PHD Gatlin setup wizard on step 2, This PC: a plain verdict that the graphics card runs the expert model" width="1100">

> PHD Gatlin is an AI program, not a person, and not for emergencies (call 911, or call or text 988 in the US). How it handles crisis messages and which laws it follows: [Safety and compliance](docs/SAFETY-AND-COMPLIANCE.md). PHD Gatlin is free, open-source software that runs only on your own computer: the person who downloads and installs it is the operator of that installation.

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
| Web app: chat, the belt strip with freshness labels, the drum, sign-in once per 30 days (`web/phd_server.py`) | working against stub models | `python3 tests/run_server_offline.py` |
| Document studio: notes, make a document, edit, download .md/.html, print or save as PDF | working | same |
| Automatic belt refresh on start (signed index, Ed25519 checked in pure Python, SHA-256, safe unzip, test-load, archive the old belt) | working; switched on when the publisher key ships | `python3 tests/run_update_offline.py` |
| Windows one-PC setup core (`windows/phd_setup.py`): hardware check with a plain verdict, resumable SHA-256-checked downloads, a local root limited to home.arpa (same rule as Pin 0), the hosts line with backup, the one elevated step, HTTPS on `phd.home.arpa` | working, tested on Linux CI; not yet run on Windows | `python3 tests/run_windows_setup_offline.py` |
| Pinned downloads (`windows/components.json`): llama.cpp b13707 for Windows (CPU, CUDA 12.4, Vulkan), gpt-oss-20b MXFP4 (Apache-2.0), EmbeddingGemma 300M (Gemma Terms of Use, downloaded on your PC, not redistributed) | pinned with SHA-256 | |
| Launcher (`windows/phd_launch.py`): one launcher at a time, each model server started only if its port is free (a healthy one is reused, a foreign one stops the launch with a plain message), Pin 0's model flags, HTTPS page on `phd.home.arpa`, opens the browser | working, tested on Linux CI with stand-in model servers | `python3 tests/run_launch_offline.py` |
| Setup wizard (`windows/setup_server.py` + `setup_page/`): 8 steps on a local page (this PC, belts, downloads with progress, address and padlock with ONE admin prompt, passphrase, start with Windows, done); token-protected, 127.0.0.1 only | working, tested on Linux CI | `python3 tests/run_wizard_offline.py` |
| Windows installer (`windows/build-msi.py`): a per-machine MSI with the official Python 3.12.10 embeddable package (SHA-256 pinned) and the cryptography wheels (checked against PyPI's digests); Start menu: **PHD Gatlin** (setup the first time, then the app) and **remove address and certificate**. The AI models are downloaded by setup, not shipped. | builds in CI (about 16 MB); **not yet installed on a real Windows PC**; not released | CI job `msi` |
| Belt 1 Home Front (`belts/home-front/`, 14 experts, v2026.12.25.3) | **draft**; high-risk experts graded once, changed since, re-check pending | `python3 tests/run_belts_offline.py` |
| Belt 2 Paperwork and Rights (`belts/paperwork-rights/`, 14 experts, v2026.12.25.3) | **draft**; high-risk experts graded once, changed since, re-check pending | `python3 tests/run_belts_offline.py` |
| Belt 3 Work and Growth (`belts/work-growth/`, 14 experts, all low risk) | **draft** | `python3 tests/run_belts_offline.py` |
| Belt 4 Mind, Body and Everyday Life (`belts/mind-body-everyday-life/`, 14 experts, 5 high risk) | **draft, not yet graded**. Routing across all four belts (v2.5 lineup, pack d05aaedd), 336 questions, real embedding model: 262 right, 5 wrong, 69 need the chat tie-break (right expert offered in 59). Target before release: 90% right with no high-risk misroutes. | `python3 tests/run_belts_offline.py` |
| PHD tab for Pin 0 | next | |
| The four belts (56 experts) | being written | |

PHD Gatlin is built from [Pin 0](https://github.com/indicaindependent/pin0)'s design, without the app builder. Existing Pin 0 chamber packs load unchanged.

## Try it (developers)
```
python3 web/setpass.py                 # once: choose a passphrase
PHD_HOME=~/.phd-gatlin python3 web/phd_server.py
```
Put belts in `~/.phd-gatlin/belts/<name>/` (a `belt.json` plus its 14 cartridge files). It needs a local chat model on port 8091 and an embedder on 8092 (OpenAI-style). The Windows installer will set all of this up.

## License
Code: Apache-2.0 ([LICENSE](LICENSE)). Expert belts: CC BY 4.0 (published with each belt).

The project publishes the software; it does not host or run it. Whoever downloads and installs PHD Gatlin is the operator of that installation, as described in [Safety and compliance](docs/SAFETY-AND-COMPLIANCE.md#who-the-operator-is).

Indica Independent Media.
