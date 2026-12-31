# Changelog

PHD Gatlin is an offline local AI tool. Installers are on the [releases page](../../releases).

## 0.4.3

Safer saving, and a newer Python inside.

- PHD Gatlin now saves the Windows hosts file, its settings and its passphrase file by swapping in a finished copy, so a crash or power cut is much less likely to leave a half-written file. If Windows refuses the swap, it saves the older way and checks the result.
- If another program edits the hosts file at the same moment, its change is kept. If the change can't be saved, the file is put back as it was.
- If Firefox already has a policy file PHD Gatlin can't read, that file is left alone. Before, it could be replaced, or stop setup.
- Security: the one step that runs as administrator no longer writes into folders your own account can change. Before, a harmful program already running on the PC could have used a planted link there to write a file into a protected folder. This affected 0.4.2 and earlier. It also finds the hosts file and Windows' own tools through Windows itself, and checks our certificate file before using it to remove anything. A Firefox installed just for you, or outside Program Files, is now covered by the Windows-wide Firefox setting only.
- The bundled Python is now 3.14.11 (it was 3.12.10).
- The help text says that a support log on a Desktop kept in OneDrive is also uploaded to your own cloud storage.

## 0.4.2

Setup is easier to finish, and tells you what went wrong.

- If the Windows admin step fails, setup now says why and shows the error code. Before, nearly every failure showed the same message.
- Setup opens where you left off instead of starting again at step 1.
- Setup tells you when the Windows permission window may be hidden, and where to look for it.
- The first checkbox is larger, and the page says it turns on the Start button.
- If PHD Gatlin or its setup can't open, you get a message instead of nothing. Opening it twice during setup shows the same setup page.
- On PCs with less than 24 GB of memory, setup no longer offers to start PHD Gatlin with Windows.
- The support log is saved to your real Desktop, including one kept in OneDrive, and now records setup steps.
- An answer is no longer lost if the settings file can't be read as it finishes.

## 0.4.1

Safer on AMD PCs. One installer for AMD, Intel and NVIDIA.

- On a PC with an AMD card and graphics built into the processor, **Test my graphics** could pick the built-in ones, which borrow about 12 GB of the PC's own memory. It now always prefers the real card, and leaves built-in graphics alone on PCs with less than 32 GB.
- If the PC or the app goes down while the graphics start or while they write an answer, the next start uses the processor and doesn't try the graphics again unless you ask.
- If the graphics fail to start, the app opens on the processor instead of not opening.
- On PCs with less than 24 GB of memory, setup warns that Windows may feel slow, and upgrading turns off starting with Windows (the model used to load at every sign-in).
- The model runs at a lower priority, so Windows and other programs go first.
- Setup could damage accented letters in comments in the Windows hosts file. It no longer does, and installing 0.4.1 puts those lines back from the backup.
- Upgrading goes back to the processor if an older version had switched to Intel or AMD graphics. Choose **Test my graphics** to try them again.
- The support log now lists your graphics, drivers, memory, and the times and codes of recent Windows crashes.

Not tested on a real AMD PC before release.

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
