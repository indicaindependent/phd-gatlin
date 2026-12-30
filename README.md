# PHD Gatlin

![PHD Gatlin: an offline local AI tool for your own Windows PC](docs/images/banner.svg)

**An offline local AI tool for your own computer.** Use it for writing, code, design, planning, research and fixing things around the house. The model runs on your PC and your work stays on your PC. Setup needs the internet once, to download the model (about 12 GB). After that it works offline.

> PHD Gatlin is an AI program, not a person, and **not for emergencies**: in the US call 911, or call or text 988. A **Need help now** button is always on screen. It has no crisis detector. See [docs/SAFETY-AND-COMPLIANCE.md](docs/SAFETY-AND-COMPLIANCE.md).

**[Download the Windows installer](../../releases/latest)** | **[Get expert belts](https://github.com/indicaindependent/expert-belts)**

![PHD Gatlin answering a question, with the drum of belts on the left and notes on the right](docs/images/answer.png)

## Who it's for

People who want an AI helper that runs on their own Windows PC instead of a website: for drafting, code, design ideas, planning, research and fixing things. You don't need an account, and after setup it doesn't need the internet. It is not a replacement for a doctor, lawyer, electrician or any other professional, and it can be wrong.

## What you need

Read from the setup code (`windows/phd_setup.py` and `windows/components.json`):

| | |
|---|---|
| System | Windows, 64-bit (the installer is x64) |
| Memory | 16 GB or more. Setup stops on less. |
| Free disk | About 14 GB. Setup stops on less. |
| Download during setup | About 12 GB for the AI model (gpt-oss-20b), plus the engine that runs it: about 30 MB, or about 780 MB more with an NVIDIA card |
| Graphics | Optional. An NVIDIA card with about 12 GB of memory runs the model on the card. Otherwise it runs on the processor, which works but is slower. With Intel or AMD graphics, **Menu > Test my graphics** measures both and keeps the faster one. An AMD or Intel card needs about 12 GB of its own memory; graphics built into the processor are only tried on PCs with 32 GB or more. |
| Expert belts | Optional. The first belt you add downloads a small routing model, about 334 MB. |

No speed is promised: it depends on your PC. The app shows each step while it works, so you can see what it's doing.

## Install (Windows)

> **The installer is not code-signed yet**, so Windows SmartScreen may say "Windows protected your PC" or show an unknown publisher. Before you run it, check its SHA-256 against the one on the release page. In PowerShell: `Get-FileHash .\PHD-Gatlin-<version>-x64.msi`. If it matches, choose **More info > Run anyway**.

1. Run `PHD-Gatlin-<version>-x64.msi`.
2. Open **PHD Gatlin** from the Start menu. The first time, setup opens. Its first screen asks you to confirm: "I am installing PHD Gatlin on my own computer and I am the operator of this installation." Setup can't continue until you tick it. Your answer is saved on this computer with the date and app version.
3. Setup checks your PC, downloads the model, sets the local address `https://phd.home.arpa` and a passphrase, then opens the app.

Silent installs must confirm the same statement on the command line, or the installer refuses:

```
msiexec /i PHD-Gatlin-<version>-x64.msi /qn OPERATOR_ACCEPTED=1
```

Upgrading: install the new version over the old one. Your model, passphrase, notes, settings and belts are kept. Uninstalling removes the certificate, the local address line and the Firefox setting it added.

## What it keeps from you

- Conversations are remembered for at most 12 hours.
- Notes, documents, export and passphrase sign-in stay on your PC.
- The two local model servers only accept requests carrying a private key kept on your PC, so web pages, and programs that don't have the key, can't use them.

## Expert belts (optional)

PHD Gatlin works on its own. A **belt** adds 14 focused experts on one subject, such as home repair or car repair. No belts are included.

1. Download a belt. Don't unzip it.
   - **[Expert Belts](https://github.com/indicaindependent/expert-belts)**: five belts, 70 experts (home repair, car repair, design and more).
   - **[Coding Belt](https://github.com/indicaindependent/coding-belt)**: one belt with an expert for each of 14 programming languages.
2. In the drum on the left, click **Add belts** and pick the zip, or drop it on the panel. The first time, the app also downloads a small model (about 334 MB) that matches questions to experts.
3. Click a belt, in the drum or in the list, to see its experts, what each covers and its sources. Use the switch to turn a belt on or off, or **Ask this expert** to choose one yourself.

![The belt window with its 14 experts](docs/images/belt.png)

You can [build your own belt](https://github.com/indicaindependent/expert-belts/blob/main/docs/BUILD-YOUR-OWN.md).

### How a question finds an expert

![How a question finds an expert](docs/images/how-a-question-finds-an-expert.svg)

## Why an answer takes time

The AI model loads into memory once, when you open the app. For each question the app picks an expert, the model reads that expert's brief, thinks, then writes. The page shows each step as it happens. On a PC without a fast graphics card, reading the brief is the slow part. Follow-up questions to the same expert are quicker, because the model keeps what it already read. **Think longer** gives a hard question more thinking time.

If your PC has Intel or AMD graphics, **Menu > Test my graphics** measures both ways and keeps the faster one.

## If something goes wrong

**Menu > Save log for support** makes a file you can send. It's built to leave out your questions, answers and passphrase, but have a look before sending it. If the app won't open, use the Start menu item **PHD Gatlin - save log for support**, which puts the file on your Desktop.

If your Desktop is kept in OneDrive or another cloud folder, that file is also uploaded to your own cloud storage. Delete it when you no longer need it. PHD Gatlin itself sends it nowhere.

The installer isn't code-signed yet, so Windows may show an "unknown publisher" warning. Check the file against the SHA-256 on the release page.

Common problems:

| What you see | What to do |
|---|---|
| "Windows protected your PC" | The installer isn't signed yet. Check the SHA-256, then **More info > Run anyway**. |
| Setup says memory or disk is too low | It needs 16 GB of memory and about 14 GB free. Free space, then run setup again. |
| Belts are installed but the app started without them | The small routing model isn't there yet: choose **Download routing model**. |
| A belt won't add | The message says why. Belts must be the .zip from [expert-belts](https://github.com/indicaindependent/expert-belts), not unzipped. |

## Build and test

```
python3 windows/build-msi.py --out dist
python3 tests/run_universal_offline.py   # and the other tests/run_*_offline.py
```

The installer bundles the official Python 3.14.11 embeddable package for Windows x64, checked against a recorded SHA-256 at build time. Every pull request runs the offline tests, builds the MSI, installs it on a real Windows runner, and upgrades a running 0.4.2 to the new version.

The research and testing behind each version, including what failed and what wasn't tested, is in [docs/research-and-testing.md](docs/research-and-testing.md).

## Changes, contributing and security

- [CHANGELOG.md](CHANGELOG.md)
- [CONTRIBUTING.md](CONTRIBUTING.md)
- [SECURITY.md](SECURITY.md): please report security problems privately.

## License

Apache-2.0. See [LICENSE](LICENSE).
