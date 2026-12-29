# PHD Gatlin

**An offline local AI tool for your own computer.** Use it for writing, code, design, planning, research and fixing things around the house. The model runs on your PC and your work stays on your PC. Setup needs the internet once, to download the model (about 13 GB). After that it works offline.

> PHD Gatlin is an AI program, not a person, and **not for emergencies**: in the US call 911, or call or text 988. A **Need help now** button is always on screen. It has no crisis detector. See [docs/SAFETY-AND-COMPLIANCE.md](docs/SAFETY-AND-COMPLIANCE.md).

**[Download the Windows installer](../../releases/latest)** | **[Get expert belts](https://github.com/indicaindependent/expert-belts)**

![PHD Gatlin answering a question, with the drum of belts on the left and notes on the right](docs/images/answer.png)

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

## Expert belts (optional)

PHD Gatlin works on its own. A **belt** adds 14 focused experts on one subject, such as home repair or car repair. No belts are included.

1. Download a belt from **[expert-belts](https://github.com/indicaindependent/expert-belts)**. Don't unzip it.
2. In the drum on the left, click **Add belts** and pick the zip, or drop it on the panel. The first time, the app also downloads a small model (about 334 MB) that matches questions to experts.
3. Click a belt, in the drum or in the list, to see its experts, what each covers and its sources. Use the switch to turn a belt on or off, or **Ask this expert** to choose one yourself.

![The belt window with its 14 experts](docs/images/belt.png)

You can [build your own belt](https://github.com/indicaindependent/expert-belts/blob/main/docs/BUILD-YOUR-OWN.md).

## Why an answer takes time

The AI model loads into memory once, when you open the app. For each question the app picks an expert, the model reads that expert's brief, thinks, then writes. The page shows each step as it happens. On a PC without a fast graphics card, reading the brief is the slow part. Follow-up questions to the same expert are quicker, because the model keeps what it already read. **Think longer** gives a hard question more thinking time.

If your PC has Intel or AMD graphics, **Menu > Test my graphics** measures both ways and keeps the faster one.

## If something goes wrong

**Menu > Save log for support** makes a file you can send. It's built to leave out your questions, answers and passphrase, but have a look before sending it. If the app won't open, use the Start menu item **PHD Gatlin - save log for support**.

The installer isn't code-signed yet, so Windows may show an "unknown publisher" warning. Check the file against the SHA-256 on the release page.

## Build and test

```
python3 windows/build-msi.py --out dist
python3 tests/run_universal_offline.py   # and the other tests/run_*_offline.py
```

## License

Apache-2.0. See [LICENSE](LICENSE).
