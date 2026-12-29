# PHD Gatlin

**An offline local AI tool for your own computer.** Use it for writing, code, design, planning, research and fixing things around the house. The model runs on your PC and your work stays on your PC. Setup needs the internet once, to download the model (about 13 GB). After that it works offline.

> PHD Gatlin is an AI program, not a person, and **not for emergencies**: in the US call 911, or call or text 988. A **Need help now** button is always on screen. It has no crisis detector. See [docs/SAFETY-AND-COMPLIANCE.md](docs/SAFETY-AND-COMPLIANCE.md).

> **Status: 0.2.0 is in final testing. There is no release to download yet.**

## Install (Windows)

1. Run `PHD-Gatlin-<version>-x64.msi`.
2. Open **PHD Gatlin** from the Start menu. The first time, setup opens. Its first screen asks you to confirm: "I am installing PHD Gatlin on my own computer and I am the operator of this installation." Setup can't continue until you tick it. Your answer is saved on this computer with the date and app version.
3. Setup checks your PC, downloads the model, sets the local address `https://phd.home.arpa` and a passphrase, then opens the app.

Silent installs must confirm the same statement on the command line, or the installer refuses:

```
msiexec /i PHD-Gatlin-<version>-x64.msi /qn OPERATOR_ACCEPTED=1
```

## What it keeps from you

- Conversations are remembered for at most 12 hours.
- Notes, documents, export and passphrase sign-in stay on your PC.

## Optional add-on

Skill sets ("belts") can be added to the data folder by hand. None are shipped, and with none added the app makes no belt requests and starts no extra model.

## Build and test

```
python3 windows/build-msi.py --out dist
python3 tests/run_universal_offline.py   # and the other tests/run_*_offline.py
```

## License

Apache-2.0. See [LICENSE](LICENSE).
