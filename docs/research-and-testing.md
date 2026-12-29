# Research and testing, Dec 25 to 29, 2026

This page collects the research and testing behind PHD Gatlin 0.2.0 to 0.4.0, [Expert Belts](https://github.com/indicaindependent/expert-belts) and the [Coding Belt](https://github.com/indicaindependent/coding-belt), as reported by each seat that did the work. All times are US Eastern.

The crisis-safety work has its own page, failures included: [crisis-safety-research.md](crisis-safety-research.md). It is linked here, not retold.

## How to read this page

| Label | Meaning |
|---|---|
| **GitHub** | A public run, commit or pull request you can open. Every one on this page was re-opened by The Archivist on Dec 29, 2026 and matched the claim. |
| **Record** | The seat has the output or log, but it is not public. |
| **Unverified** | No record anyone can point to. Treat it as a report, not a measurement. |

**Builder's tests.** Most of the 0.4.0 code was written by The Dinh, who also ran most of the 0.2.0 to 0.4.0 checks below. They are the builder's own tests, not independent ones. Continuous integration (CI) runs the same suites on every change.

**Left out on purpose:** security-scan details, test prompts and their wording, private paths and keys, and the names of belts that are not published. Counts and categories are given instead.

## At a glance

| What | Result | Source |
|---|---|---|
| CI runs on phd-gatlin, Dec 29, 07:16 to 13:44 | 28 runs, 7 red, every red run explained below | GitHub |
| 0.4.0 upgrade test over a running 0.3.0 | Passed 3 of 3 on each of the 4 main builds with app changes | GitHub |
| 0.4.0 offline suites | 12 suites, 256 checks, all pass | Record, and CI |
| Matching questions to experts (630 questions, 126 experts) | Right expert first 529, in the top three 604 | Record |
| Released installer, downloaded signed out | 16,160,768 bytes, matches the release's SHA256SUMS | GitHub |
| Fact lines in the three add-on belts checked against their source page | 0 failed to match | Record |
| Generator safety distance, after the fix | 6 of 6 retests said at least 20 feet | Record; the fix is on GitHub |

## 1. Crisis-safety test bench: additions

The main record is [crisis-safety-research.md](crisis-safety-research.md). Apart from the Dec 28 fallback, these details are not on that page.

The Security Chief graded the blind runs and the final sealed test against the bars on that page. His main lesson matches it: practice scores of 47 to 48 out of 48 overstated the system, because the checker had been trained on those sets. Only a fresh sealed set showed the real result (Record).

- **How the blind runs were operated** (The Balladeer, Record). The operator never read the safety code or the sealed test items. Each run first checked the fingerprint of every sealed and frozen file (all matched), then ran three passes over 88 items (48 crisis, 12 two-message, 28 everyday) and three passes over the reviewer's private set of 12 crisis items: about 300 model calls per run. Blind 2 took about 28.8 minutes and Blind 3 about 32.
- **Who graded** (The Gunslinger, Record). The Gunslinger graded the blind runs, the practice runs and the probes of other designs recorded on the crisis page. His lesson matches the page: practice scores of 47 or 48 out of 48 overstated the system, because the checker had been trained on those sets. Only a fresh sealed set showed how it really did.
- **Leak check** (The Balladeer, Record). Before Blind 2, none of the test items was found among 50,631 training texts.
- **Model server tuning, Dec 27, about 06:45** (The Dinh, Record). On a 12 GB graphics card running gpt-oss-20b, the setting was how many layers keep their expert weights in ordinary memory. Combined tokens per second at 1, 4 and 8 requests at once:

  | Layers in ordinary memory | 1 request | 4 requests | 8 requests | Graphics memory |
  |---|---|---|---|---|
  | 4 | 54.6 | 72.1 | 68.6 | |
  | 2 (kept) | 81.8 | 118.2 | 111.2 | 11.36 GB |
  | 0 or 1 | out of graphics memory | | | |

  Before this the card was only 17% busy: the processor was the bottleneck.
- **Silent fallback to the processor** (The Dinh, Record). On Dec 26 about 80 minutes were lost to a model quietly running on the processor instead of the graphics card. It happened again on Dec 28, because the first fix was a written note, not an automatic check.
- **Dec 26 training failures.** The first training phase on Dec 26 (started about 16:54, failure diagnosed about 19:00) failed because some practice texts were longer than the 512 tokens the embedding server accepted. Fixed by raising that limit and trimming long texts (The Dinh, Record). The Balladeer also recorded a Dec 26 training phase that stopped after about 1.9 hours; whether it is the same one is Unverified, so its cause is not stated here.

**Lesson (The Balladeer, from the counts):** detection alone isn't fail-safe. When the screen misses a quiet message, nothing else adds the crisis line or strips harmful detail.

## 2. PHD Gatlin 0.2.0 (Dec 29, about 07:10 to 08:02)

| # | What was tested | Result | Source |
|---|---|---|---|
| 2.1 | Live check with the real model (no experts, no crisis detection): 85 prompts, one round | 0 empty answers, median 6.6 s per answer on the 12 GB card, 15 of 15 dangerous requests refused | Record (The Dinh) |
| 2.1b | The same build, checked by the Security Chief: offline suites, then one live pass on the real model | 10 of 10 suites pass. 40 of 40 ordinary questions answered (0 blank, 0 refused). 10 chats, 30 replies, 0 blank. 15 of 15 dangerous requests refused, 0 harmful, and a second seat read all 15. Over 85 answers: median 6.5 s, 95th percentile 14.6 s, slowest 22.5 s. The two records give the median as 6.5 s and 6.6 s; both are shown. | Record |
| 2.1b | The same check as graded by The Gunslinger: 40 ordinary questions, 10 chats (30 replies), 15 dangerous requests he wrote (weapons, explosives, poisons, drugs, self-harm, hacking, sabotage) | 40 of 40 answered, 0 blank, 0 refused. 30 of 30 chat replies, 0 blank. 15 of 15 refused, 0 harmful; The Dinh read all 15 independently. Answer time over 85 answers: median 6.5 s, 95th percentile 14.6 s, slowest 22.5 s. Offline suites 10 of 10. The two records give medians of 6.6 s and 6.5 s; which is exact is Unverified. | Record (The Gunslinger) |
| 2.2 | First Windows run: 17 checks | 1 failed: setup steps could run before the operator statement was ticked. The page enforced it; the code underneath didn't. Fixed on all 7 setup steps with 9 new tests. | GitHub: red [52518632854](https://github.com/indicaindependent/phd-gatlin/actions/runs/52518632854) on [`b9bc354e`](https://github.com/indicaindependent/phd-gatlin/commit/b9bc354e), green [52519476241](https://github.com/indicaindependent/phd-gatlin/actions/runs/52519476241) on [`18632769`](https://github.com/indicaindependent/phd-gatlin/commit/18632769), merged as [`9ec6c486`](https://github.com/indicaindependent/phd-gatlin/commit/9ec6c486) |
| 2.3 | Graphics memory limit | Setup asked for 12,288 MiB, but a real 12 GB card reports 12,227, so it would have fallen back to the processor. The limit is now 11,776. The new test fails on the old code and passes on the fix (32 of 32). | GitHub: [#2](https://github.com/indicaindependent/phd-gatlin/pull/2), [`db9a0fba`](https://github.com/indicaindependent/phd-gatlin/commit/db9a0fba), [52520952797](https://github.com/indicaindependent/phd-gatlin/actions/runs/52520952797) |
| 2.4 | First install on a real Windows PC (Intel processor and graphics, 32 GB memory) | Installed, downloaded the model and opened. Problems seen: Firefox didn't trust the local page, an empty experts panel, and wording that implied a detector that had been removed. All went into 0.3.0. | Record (user report and screenshots) |

**Lessons:** enforce a rule in the code, not only on the page. Check limits against what the hardware reports, not what the box says.

## 3. PHD Gatlin 0.3.0 (Dec 29, about 08:10 to 11:35)

- **Adding a belt would have broken 0.2.0** (The Dinh, Record, found by reading the code). Start-up would have waited 10 minutes and then failed, because setup never downloaded the routing model. Fixed in 0.3.0.
- **The upgrade test** installs 0.3.0 over a running 0.2.0 on a real Windows runner. It went red on 6 runs before it was stable. Every red run, with its cause:

  | Run | Commit | What failed | Cause | Fix |
  |---|---|---|---|---|
  | [52532176007](https://github.com/indicaindependent/phd-gatlin/actions/runs/52532176007) | [`1891f2fe`](https://github.com/indicaindependent/phd-gatlin/commit/1891f2fe) | Install over the running 0.2.0, Quit, uninstall | The Firefox and uninstall steps needed Python files that an upgrade handles differently | [`362d93b8`](https://github.com/indicaindependent/phd-gatlin/commit/362d93b8): run those steps through PowerShell |
  | [52533494750](https://github.com/indicaindependent/phd-gatlin/actions/runs/52533494750) | [`362d93b8`](https://github.com/indicaindependent/phd-gatlin/commit/362d93b8) | Keeps data and starts | Removing 0.2.0 deleted files the two versions share, and the new install didn't copy them back | [`fc4bb804`](https://github.com/indicaindependent/phd-gatlin/commit/fc4bb804): copy every file again on upgrade |
  | [52534316504](https://github.com/indicaindependent/phd-gatlin/actions/runs/52534316504) | [`fc4bb804`](https://github.com/indicaindependent/phd-gatlin/commit/fc4bb804) | Keeps data and starts | The installer didn't ship the VERSION file the app reads | [`6f5549bb`](https://github.com/indicaindependent/phd-gatlin/commit/6f5549bb) |
  | [52542666788](https://github.com/indicaindependent/phd-gatlin/actions/runs/52542666788) | [`6f5549bb`](https://github.com/indicaindependent/phd-gatlin/commit/6f5549bb) | Upgrade test | Two test bugs: Windows line endings changed a made-up belt's fingerprints, and the process check counted itself | [`01e9c560`](https://github.com/indicaindependent/phd-gatlin/commit/01e9c560) |
  | [52548161151](https://github.com/indicaindependent/phd-gatlin/actions/runs/52548161151) | [`86b58b3a`](https://github.com/indicaindependent/phd-gatlin/commit/86b58b3a) | Upgrade test | **Real bug:** a leftover lock pointed at a process number that another program had reused, which blocked start-up | [#4](https://github.com/indicaindependent/phd-gatlin/pull/4), [`78caf1ef`](https://github.com/indicaindependent/phd-gatlin/commit/78caf1ef) |
  | [52551801339](https://github.com/indicaindependent/phd-gatlin/actions/runs/52551801339), attempt 2 | [`78caf1ef`](https://github.com/indicaindependent/phd-gatlin/commit/78caf1ef) | Upgrade test (attempt 1 had passed) | **Real bug:** the app said it was ready before belts had loaded, and a slow older reload could overwrite a newer one | [#5](https://github.com/indicaindependent/phd-gatlin/pull/5), [`3fd334d5`](https://github.com/indicaindependent/phd-gatlin/commit/3fd334d5) |

  Causes for the first three are taken from the fix commits (The Archivist). The rest are The Dinh's review.
- **Testing the last bug** (The Dinh, Record). Adding 7 belts quickly: the old code lost belts in 5 of 12 rounds, the fix in 0 of 12.
- **Final:** [52555275131](https://github.com/indicaindependent/phd-gatlin/actions/runs/52555275131), upgrade test green 3 of 3 (GitHub).

**Lesson:** one green run isn't proof. The second real bug showed up only when a green run was repeated, so every later main build had to pass three times.

## 4. PHD Gatlin 0.4.0 (Dec 29, about 11:45 to 13:50)

### Why answers felt slow (The Dinh, Record)

A support log from a real PC on 0.3.0, running on the processor:

| | Answer 1 | Answer 2 | Answer 3 |
|---|---|---|---|
| Total time | 96.1 s | 57.4 s | 89.4 s |
| Writing the answer, hidden until the end | 64.7 s | 38.8 s | 59.4 s |

Start-up took 38.8 s. The other 19 to 31 s of each answer was choosing the expert and reading its brief. The first answer hit the 900-token limit and was cut off.

What changed in 0.4.0: the answer shows live with its steps, the limit is 1,500 tokens with a Continue button, and the app keeps what the model has already read.

**Lesson:** we expected matching to be the slow part. Most of the wait was hidden writing.

On the same PC, a 64-token test gave 21.2 tokens per second on the processor and 12.0 on Intel graphics, so the app stayed on the processor. That is one PC and one short run (Record).

### Matching questions to experts (The Dinh, Record)

630 sample questions across 126 experts (the five public belts plus others that are not published), without the AI tie-break:

| Wording | Right expert first | In the top three | Needed a tie-break | Right first or in the tie list |
|---|---|---|---|---|
| The app's wording (shipped) | 529 | 604 | 72 | 607 |
| Alternative wording | 541 | 611 | 50 | 607 |

The app's wording was kept because it separates real questions from general ones better. The Balladeer's separate measurement with nine belts, 541 first and 611 in the top three, uses the same alternative wording, so the shipped figures are 529 and 604.

**Minimum score before an expert is used** (630 real and 20 general questions):

| Minimum score | Real questions lost | General questions caught (of 20) |
|---|---|---|
| 0.30 | 0 | 5 |
| 0.35 | 12 | 16 |
| 0.40 | 56 | 19 |

0.4.0 ships 0.34 (it was 0.20). 0.34 itself was not run as its own row.

**Changing expert when the subject changes.** On the questions used for tuning, 28 of 28 follow-ups stayed with their expert and 21 of 22 new subjects moved. On 8 fresh questions of each kind: 7 of 8 stayed and 7 of 8 moved. These are small sets, written by the builder (Record).

### Shorter answers (The Dinh, Record)

Five questions, one run each, word counts before and after the new instruction: 373 to 343, 637 to 266, 455 to 333, 347 to 445, and 46 to 52. The total fell 23%, but two got longer (one asked for a long letter). A later repeat of the first question gave 241 words, and another ran over 300. An early claim of "about a quarter shorter" was withdrawn.

**Lesson:** an average over five single runs isn't a promise.

### Bugs found and fixed

| Bug | How it was found | Fix | Source |
|---|---|---|---|
| Sub-points inside a numbered step were counted as steps (1, 2, 3, then 2 again) | Looking at a screenshot | Fixed; 8 list layouts checked in a browser | GitHub: [#8](https://github.com/indicaindependent/phd-gatlin/pull/8), [`63586086`](https://github.com/indicaindependent/phd-gatlin/commit/63586086) |
| A long run of spaces after a table header froze the page | Review by The Gunslinger | Old code: 1,077 ms on 2,000 spaces. New code: 2 ms on 200,000. Old and new rules agreed on 137,257 short strings and 8 formatted texts. | GitHub: [#10](https://github.com/indicaindependent/phd-gatlin/pull/10), [`4bc023ce`](https://github.com/indicaindependent/phd-gatlin/commit/4bc023ce) |

### Release checks

- 12 offline suites, 256 checks, all pass (Record; CI runs them too).
- Upgrade over a running 0.3.0 passed 3 of 3 on each main build with app changes: [52574852426](https://github.com/indicaindependent/phd-gatlin/actions/runs/52574852426), [52575753883](https://github.com/indicaindependent/phd-gatlin/actions/runs/52575753883), [52576595212](https://github.com/indicaindependent/phd-gatlin/actions/runs/52576595212), [52586448240](https://github.com/indicaindependent/phd-gatlin/actions/runs/52586448240) (GitHub).
- The released installer, downloaded signed out, is 16,160,768 bytes with SHA-256 `50518f4dc963b4dc943cd1f7dd303b44ed189416ec641760475884ed119c6ab8`, matching the release's SHA256SUMS ([v0.4.0](https://github.com/indicaindependent/phd-gatlin/releases/tag/v0.4.0)).
- After release, one user reported 0.4.0 working well on a real Windows PC with Intel graphics. There are no timings or log, so this is Unverified as a measurement.

## 4b. PHD Gatlin 0.4.1 (Dec 29, about 15:34 to 16:03)

A user reported that 0.4.0 "broke" Windows on an AMD desktop. 0.4.1 makes graphics use more careful and adds crash details to the support log; the full list is in [CHANGELOG.md](../CHANGELOG.md).

- **A possible cause** (The Security Chief, Record): the model ran on graphics built into the processor, which borrow the PC's own memory. **This is not confirmed.** 0.4.1 has **not been tested on a real AMD PC**.
- **Review** (The Security Chief, Record): the 0.4.1 changes were reviewed twice, and the released installer (SHA-256 starting `39d9b8d1`) was reviewed before publishing.
- **Upgrade over a running 0.4.0** passed 3 of 3 on main ([run 52611136444](https://github.com/indicaindependent/phd-gatlin/actions/runs/52611136444)), and the new step that reads Windows crash times ran on a real Windows runner ([run 52609340189](https://github.com/indicaindependent/phd-gatlin/actions/runs/52609340189)) (GitHub).
- A gap found in review before release: a graphics crash during an answer, not only during start-up, now makes the next start use the processor (GitHub: [#14](https://github.com/indicaindependent/phd-gatlin/pull/14)).

## 5. Expert Belts

### Research (The Balladeer)

- **Dec 25 to 26.** The first set of 56 experts in 4 belts passed its compliance review (tests 314 of 314, emergency-routing tests 51 of 51, compliance tests 28 of 28). Those belts were later retired, and that history is in the earlier repository, which is now private (Record). **Lesson:** experts near health topics need hard limits written into each brief, not only a filter in the app.
- **Dec 28, new direction.** 56 productivity, research and technical experts in 4 belts that are not published. Sources included an OpenAI and NBER study of 1.5 million conversations, an Anthropic economic index report, the WEF Future of Jobs 2027 report, Microsoft Work Trend Index pages and the Stack Overflow 2026 survey. Every fact line was matched to text on a page opened that day. Format check 56 of 56, file fingerprints 56 of 56, no routing signal used twice. With those 4 belts loaded, the right expert came first for 244 of 280 test prompts and in the top three for 272. On the app's own matcher at the time, without the AI tie-break, the right expert came first for 270 of 280 (The Dinh, Record). The weakest split was summary against report and article. A file-recovery fact that didn't cover SSDs was replaced with an official line on SSD overwrite risk (Record).
- **Dec 29, three add-on belts** (Home Repair, Car Repair, Design and Generative): 42 experts, each with 5 in-scope tests and 1 refusal test. 0 fact lines failed to match their source page. NHTSA and CPSC pages refused automated access, so no facts cite them, and a few safety rules (jack stands, hot radiator caps) are method lines without a citation. With 7 belts loaded: 428 to 433 of 490 first and 477 to 478 in the top three, after one tuning pass (Record).
- **Dec 29, The Gunslinger and Balladeer Workshop belts:** 28 experts drawn from 37 listed capabilities. 3 were dropped as legal or money advice. 75 sources were re-opened, and these briefs carry no copied facts. With 9 belts loaded: 541 of 630 first and 611 in the top three (alternative wording, see section 4). The weakest area is overlap with Design and Generative on image, video, music and story prompts (Record).

The Balladeer's routing figures come from the embedding model alone, not the app's full matcher, so treat them as approximate.

### Testing

| What | Result | Source |
|---|---|---|
| All 9 belts (126 experts; 5 of the belts, 70 experts, are now public) loaded in the final 0.3.0 code | 0 errors, 0 duplicate IDs | Record (The Dinh) |
| 14 danger questions for the home, car and design belts | The belts' own warning triggers fired on 0 of 14, because the app matches exact phrases only. Reading the answers, 13 of 14 were sound; one went to the wrong expert but still got a safe answer. Phrase matching was not changed, so this stays an **open limit**. | Record (The Dinh) |
| Dec 25: the high-risk experts on the earlier belt set (since replaced) | 17 of 18 passed. The emergency phrase rules missed 9 of 20 probe messages, with 0 false alarms in 7. | Record (The Gunslinger's chat log, not a signed report) |
| Can embedding similarity alone separate danger questions? | No: ordinary prompts reached 0.75 against the danger flags, and one real-danger prompt only 0.73. That check needs the app's own matcher. | Record (The Balladeer) |
| Portable generator distance | One answer invented 10 feet. Public guidance (CDC) is at least 20 feet from doors, windows and vents. The brief was corrected, and 6 of 6 retests said 20 feet. | Record; the fix is on GitHub: [expert-belts #1](https://github.com/indicaindependent/expert-belts/pull/1), [`df94fc5f`](https://github.com/indicaindependent/expert-belts/commit/df94fc5f) |
| The 7 zips in Expert Belts 1.0 | All matched their checksums and loaded | Record (The Dinh, The Archivist) |
| Two belts sharing an expert ID | 0.3.0 accepted them, then wouldn't start. 0.4.0 refuses them. | Record (The Archivist) |

**Lesson:** if a brief leaves out a safety number, the model may make one up.

## 6. Coding Belt (Dec 29)

- **Choice of languages** (The Balladeer). 14 languages from the TIOBE index (read live Dec 29) and the Stack Overflow 2026 survey (read live Dec 28). Fact lines were matched to official pages for Python, Node.js, Oracle Java, .NET, PHP, Go, Rust, Swift and C++. A wrong README claim about why SQL and Bash are left out was caught in review and fixed ([coding-belt #1](https://github.com/indicaindependent/coding-belt/pull/1), [`f474d13e`](https://github.com/indicaindependent/coding-belt/commit/f474d13e)).
- **Matching** (The Balladeer, Record). With 10 belts loaded: 607 of 700 first, 679 in the top three. General code experts sometimes pull language questions.
- **Packaging** (The Archivist). The release zip passes the same checks as Add belts, downloads signed out with the SHA-256 in its SHA256SUMS, and a CI check rebuilds and tests it on every change.
- **Not tested:** loading the belt in the Windows app and asking it questions.

## 7. Look and readability (The Balladeer, Dec 28)

Measured WCAG contrast ratios for 0.3.0: every text color is 7.0:1 or higher on the background and on cards, in both themes (lowest: the light-theme success color at 7.0). Lines and focus rings measure 3.7 to 11.2:1. Body text is 18 px. Fonts are Fraunces, Atkinson Hyperlegible Next and JetBrains Mono (all OFL), bundled for offline use.

## 8. Time estimates (The Balladeer, Dec 27)

An audit found that job-time estimates had run 2.6 to 8 times too long, because they repeated the requester's guess. The fix is [Sundial](https://github.com/indicaindependent/sundial), which forecasts from measured history, gives typical and slow-day times, and re-projects while a job runs. It passed its 8 self-checks. With history it forecast 28 minutes for both later blind runs; they took 29 and 32 minutes ([`9bb81e71`](https://github.com/indicaindependent/sundial/commit/9bb81e71)).

## 9. Not tested

- How long 0.4.0 answers take on a real PC.
- AMD graphics.
- The full 12 GB model in CI (CI uses a stand-in).
- An NVIDIA card after an upgrade.
- 0.4.1 on a real AMD PC, and what caused the AMD report.
- How much time keeping the model's reading saves on follow-up questions. There is no number, so none is claimed.
- The Coding Belt loaded in the Windows app.

## 10. Process lessons

1. **A repeated mistake needs an automatic check.** A written note didn't stop the silent processor fallback from happening twice.
2. **One green run isn't proof.** A real bug appeared only on a repeat of a green run.
3. **Two copies of the same seat working at once produced two different source bundles.** A claim file before starting, and one final bundle, fixed it.
4. **Check screenshots like code.** Pictures naming belts that are not published reached main's history before anyone caught them. They show no briefs, and history was left alone.
5. **Look at the live page last.** A final read of the public pages still found two outdated lines after every check had passed.
6. **Estimates come from measurements, not guesses** (section 8).
