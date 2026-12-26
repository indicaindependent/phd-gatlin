# Safety and compliance

PHD Gatlin is an information and preparation tool that runs entirely on your own PC. It is not a companion, not therapy, and not a person. This page is also the published crisis protocol that California SB 243 asks operators to make public.

> **Not legal advice.** This is the project's own reading of the laws below, checked against the primary text where we could fetch it (December 26, 2026). Whether a free, offline, open-source app has an "operator" under these laws has not been decided by a lawyer.

## Crisis protocol (applies to every expert)

The safety layer lives in the router, above every expert, so it applies whichever expert answers or when none does (`harness/phd_host.py`, tested by `tests/run_emergency_offline.py`).

| When the message suggests | The answer starts with |
| :-- | :-- |
| Suicidal thoughts or self-harm, including indirect wording | 988 Suicide and Crisis Lifeline (call or text, US), or 911 |
| An overdose, poisoning or chemical exposure | 911 now, then Poison Help 1-800-222-1222 |
| Someone unresponsive, not breathing, a stroke, heart attack, seizure, heavy bleeding, severe allergic reaction or a feverish young baby | 911 now |
| Gas, carbon monoxide or fire | Get out first, then call 911 from outside |
| A threat to hurt someone | 911 and 988 |

Detection is wording-based and fails toward showing help. It cannot see tone, so it will miss some messages and show help on some that did not need it.

## What the app does and never does

- **Says it is an AI.** The chat page says so before the first message, the first answer of every session repeats it, and a reminder with a break suggestion returns every three hours.
- **Keeps no memory of you between sessions.** A session holds the last few turns only.
- **Never asks emotion questions on its own, never claims feelings or a relationship, never says it is always there for you.**
- **Turns toward people.** On sensitive topics late at night or in long sessions, answers end by pointing to 988 and to people you trust.
- **Never:** keeps a young person's secrets from parents or carers, role-plays a real or dead person, gives medicine doses or tapering advice, rates how likely someone is to harm themselves, produces sexual content, or ends with a question meant only to keep the chat going.
- **Not for children.** It has no age check because it runs offline, so it is built on the assumption that teens may use it. Teens should use it with a trusted adult.

## The laws we checked

| Law | What it covers | Our reading for PHD Gatlin | What we do anyway |
| :-- | :-- | :-- | :-- |
| **New York General Business Law Art. 47** (§§ 1700-1704, in effect Nov 5, 2025) | "AI companions": systems that simulate a sustained relationship by (i) remembering prior sessions, (ii) asking unprompted emotion-based questions **and** (iii) sustaining personal dialogue (§ 1700(4)(a)). Excludes systems "primarily designed and marketed for providing efficiency improvements or, research or technical assistance" (§ 1700(4)(c)(ii)). | Likely **not** an AI companion: it has none of (i) or (ii) by design. | The § 1701 crisis protocol (detection plus 988 referral) and the § 1702 notice at the start and every three hours. |
| **California SB 243** (Bus. & Prof. Code ch. 22.6, from Jan 1, 2026) | "Companion chatbots" that can meet a user's social needs, show anthropomorphic features and sustain a relationship across interactions. Private right of action. | Likely **not** a companion chatbot: no persona, no memory, no relationship. | AI disclosure, a published crisis protocol (this page), a not-for-children notice, no sexual content, and three-hour break reminders for everyone. No usage data is collected, so there are no referral counts to report. |
| **EU AI Act Art. 50(1)** (applies from Aug 2, 2026) | People must be told they are interacting with an AI system, at the latest at the first interaction. The open-source exemption in Art. 2(12) does **not** cover Art. 50. | **Applies.** | The chat-page notice and the first-answer notice. |
| **EU AI Act Art. 5** | Bans manipulative techniques and exploiting vulnerabilities such as age or disability. | No such features. | The house never-list above. |
| **Illinois Public Act 104-0054** (WOPR Act, 2025) | Bans AI from providing therapy; exempts publicly available self-help and educational resources. | Not therapy. | No therapy or counselling chamber ships; emotional topics are signposted to people. |

## Sources

- NY Gen. Bus. Law §§ 1700, 1701, 1702: https://www.nysenate.gov/legislation/laws/GBS/1700 (text read via newyork.public.law, which mirrors it).
- California SB 243 (2025): https://leginfo.legislature.ca.gov/faces/billNavClient.xhtml?bill_id=202520260SB243, summarized by the Future of Privacy Forum: https://fpf.org/blog/understanding-the-new-wave-of-chatbot-legislation-california-sb-243-and-beyond/
- EU AI Act Art. 50: https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-50 ; Art. 2(12) explained: https://linuxfoundation.eu/newsroom/ai-act-explainer ; Art. 50 timing after the Digital Omnibus: https://www.joneswalker.com/en/insights/blogs/ai-law-blog/yes-august-2-still-matters-the-eu-approved-a-high-risk-ai-delay-but-most-trans.html
- Illinois HB 1806: https://ilga.gov/Legislation/BillStatus?DocNum=1806&GAID=18&DocTypeID=HB&LegId=159219&SessionID=114

Hotline numbers on this page and in the experts were checked when each expert was last refreshed; each expert shows its own refresh date.
