# Changelog

PHD Gatlin is an offline local AI tool. Installers are on the [releases page](../../releases).

## 0.4.0

- Answers appear live, step by step (choosing an expert, reading its brief, thinking, writing), and **Stop** ends one at any time.
- The model keeps what it has already read, so follow-up questions to the same expert start sooner.
- **Think longer** gives a hard question more thinking time. Long answers can go on with **Continue**.
- Experts are told to keep answers short and to keep safety warnings; some answers still run long.
- A new drum on the left: switch belts on and off, search them, and open a belt to see its 14 experts, what each covers and its sources. **Add belts** lives there.
- A loading page shows while the model starts, instead of a browser error.
- The two local model servers now need a private key kept on your PC.
- A question on a new subject usually moves to a new expert.
- **Test my graphics** now counts reading time as well as writing speed.
- Two belts that share an expert ID: the second is refused when you add it, and skipped at start-up instead of stopping the app.
- Numbered steps with sub-points are numbered correctly.
- Two low-severity items from the 0.3.0 security review: the Firefox setting is only changed where PHD Gatlin's certificate exists, and the installer uses the full PowerShell path.

## 0.3.0

- Installs over 0.2.0 and keeps the model, passphrase, notes, settings, belts and operator record. Stops the old version first.
- **Quit** stops the app and both model servers.
- Intel and AMD graphics can be tested and used when they are measurably faster. NVIDIA cards with enough memory run the model on the card.
- **Add belts** takes a belt as a .zip, checks every file's fingerprint and path, and downloads the routing model when first needed. Belts can be listed and removed. No belts ship with the app.
- Firefox trusts the local page; uninstall removes the certificate, the local address line and the Firefox setting.
- **Save log for support** makes a log built to leave out questions, answers and the passphrase.
- New colours and three bundled fonts.

## 0.2.0

- First Windows installer. Setup checks the PC, downloads the model, sets the local address `https://phd.home.arpa` and a passphrase.
- The operator statement must be confirmed before setup continues, including for silent installs (`OPERATOR_ACCEPTED=1`).
- A **Need help now** button is always on screen. PHD Gatlin has no crisis detector and is not for emergencies.
