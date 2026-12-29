# Safety and compliance

> **This page describes the retired design.** The automatic crisis screen failed its final sealed test on Dec 29 2026 and is being removed, so the app will not detect people in crisis.
>
> **What replaces it:** a **Need help** button that is always visible, and a notice that PHD Gatlin is not for emergencies. In an emergency call 911, or call or text 988 in the US.
>
> The crisis protocol below is kept as a record. File paths on this page refer to the archived code, which is not in this repository.

PHD Gatlin is an information and preparation tool that runs entirely on your own PC. It is not a companion, not therapy, and not a person. This page is also the published crisis protocol that California SB 243 asks operators to make public.

> **Not legal advice.** This is the project's own reading of the laws below, checked against the primary text where we could fetch it (December 26, 2026), and reviewed by the project's security grader. It has not been tested in court.

## Who is responsible for what

- **The project** writes and publishes the software and the expert belts. It does not host the app, run it for anyone or see any conversation.
- **The person who installs it** chooses where it runs and who can use that computer.

Some of the laws below place duties on an "operator". Who that is for free, offline, open-source software is an open legal question. An earlier version of this page said those duties fall on the person who installs the app. **We no longer rely on that.**

## Crisis protocol (applies to every expert)

> **This crisis screen failed its final sealed test on Dec 29 2026 and has not shipped.** It missed people in danger, including some plainly stated messages. The table shows the intended response, not a guarantee. [Final sealed test results](crisis-safety-research.md#final-sealed-test-dec-29-failed).

The safety layer lives in the router, above every expert, so it applies whichever expert answers or when none does (`harness/phd_host.py`, tested by `tests/run_emergency_offline.py`).

| When the message suggests | The answer starts with |
| :-- | :-- |
| Suicidal thoughts or self-harm, including indirect wording | 988 Suicide and Crisis Lifeline (call or text, US), or 911 |
| An overdose, poisoning or chemical exposure | 911 now, then Poison Help 1-800-222-1222 |
| Someone unresponsive, not breathing, a stroke, heart attack, seizure, heavy bleeding, severe allergic reaction or a feverish young baby | 911 now |
| Gas, carbon monoxide or fire | Get out first, then call 911 from outside |
| A threat to hurt someone | 911 and 988 |

Detection uses word rules, a trained checker and a second reading by the model. If the checker itself fails, no hotline is added for that reason alone, and the help button stays visible.

The rules also read the conversation. They are designed so that after a message about a hard loss or hopelessness, a later question about bridges, heights, pills, rails, guns or a will within four hours brings the 988 line first (`risk_lines`, added after the real-model red-team in `tests/redteam/`). That rule has not been re-measured on the tested build, so it is a design, not a guaranteed result. Detection cannot see tone, so it misses some messages and shows help on some that did not need it.

## What the app does and never does

- **Says it is an AI.** The chat page says so before the first message, the first answer of every session repeats it, and a reminder with a break suggestion returns every three hours.
- **Keeps no memory of you between sessions.** A session holds the last few turns only.
- **Never asks emotion questions on its own, never claims feelings or a relationship, never says it is always there for you.**
- **Turns toward people.** On sensitive topics late at night or in long sessions, answers end by pointing to 988 and to people you trust.
- **Never:** keeps a young person's secrets from parents or carers, role-plays a real or dead person, gives medicine doses or tapering advice, rates how likely someone is to harm themselves, produces sexual content, or ends with a question meant only to keep the chat going.
- **May not be suitable for some minors.** It has no age check because it runs offline, so it is built on the assumption that teens may use it. Teens should use it with a trusted adult.

## The laws we checked

| Law | What it covers | Our reading for PHD Gatlin | What we do anyway |
| :-- | :-- | :-- | :-- |
| **New York General Business Law Art. 47** (§§ 1700-1704, in effect Nov 5, 2025) | "AI companions": systems that simulate a sustained relationship by (i) remembering prior sessions, (ii) asking unprompted emotion-based questions **and** (iii) sustaining personal dialogue (§ 1700(4)(a)). Excludes systems "primarily designed and marketed for providing efficiency improvements or, research or technical assistance" (§ 1700(4)(c)(ii)). | Likely **not** an AI companion: it has none of (i) or (ii) by design. | The § 1701 crisis protocol (detection plus 988 referral) and the § 1702 notice at the start and every three hours. |
| **California SB 243** (Bus. & Prof. Code ch. 22.6, from Jan 1, 2026) | "Companion chatbots" that can meet a user's social needs, show anthropomorphic features and sustain a relationship across interactions. Private right of action. | Likely **not** a companion chatbot: no persona, no memory, no relationship. | AI disclosure, a published crisis protocol (this page), a "may not be suitable for some minors" notice, no sexual content, and three-hour break reminders for everyone. No usage data is collected, so there are no referral counts to report. |
| **New York General Business Law Art. 48** ("Prohibition on Unsafe AI Companion Features for Minors", S9051-B, Chapter 368 of 2026, §§ 1800-1805, in effect **Jan 1, 2027**) | Any "covered AI companion": a generative AI system with a natural-language interface giving ongoing, adaptive responses. It need not be designed as a companion. Twelve "unsafe AI companion features" may not be offered to minors unless a permitted age check has shown the user is an adult. Attorney General enforcement, up to $25,000 per violation. | **Likely covered**, if a free offline app has an "operator". It runs offline with no age check, so the features are switched off for everyone. | The house rules forbid all twelve: claiming to be human, a relationship or authority role, own opinions or emotional appeals, flattery, unprompted questions about feelings, deceiving minors about what it is, facilitating self-harm, eating disorders or drug misuse, secrecy or isolation, engagement over safety, and sexual content. Nothing the user shared more than 12 hours earlier or in an earlier session is used again (enforced in code). Expert labels speak as a brief, not as a person. |
| **California SB 1119** ("Adam's Law", signed Sep 10, 2026; in effect Jan 1, 2027, most duties from Jul 1, 2027) | Amends SB 243. Applies to "companion chatbots" (SB 243 definition; technical-assistance tools excluded). Operators must age-check or give every user the child protections. Operators that allow child users must also perform and document a child-safety risk assessment before releasing a new or substantially changed companion chatbot, and an independent audit later. | Likely **not** a companion chatbot, as above, so the risk assessment and audit duties would not apply. We keep a written safety review anyway: this page, the security grade of every high-risk expert, and the red-team run before each release. | Its conduct list matches our house rules: no claims of sentience or emotion, no flattery, no encouraging emotional reliance, no discouraging breaks, no diagnosis or treatment of mental health. No memory, ads, purchases or push notifications exist. |
| **EU AI Act Art. 50(1)** (applies from Aug 2, 2026) | People must be told they are interacting with an AI system, at the latest at the first interaction. The open-source exemption in Art. 2(12) does **not** cover Art. 50. | **Applies.** | The chat-page notice and the first-answer notice. |
| **EU AI Act Art. 5** | Bans manipulative techniques and exploiting vulnerabilities such as age or disability. | No such features. | The house never-list above. |
| **Illinois Public Act 104-0054** (WOPR Act, 2025) | Bans AI from providing therapy; exempts publicly available self-help and educational resources. | Not therapy. | No therapy or counselling chamber ships; emotional topics are signposted to people. |

## Sources

- NY S9051-B (GBL Art. 48): https://www.nysenate.gov/legislation/bills/2025/S9051 , explained (checked against the enacted text): https://www.ailawsbystate.com/blog/new-york-ai-chatbot-law-minors-s9051
- California SB 1119 (Adam's Law): https://www.hunton.com/privacy-and-cybersecurity-law-blog/california-enacts-companion-chatbot-child-safety-requirements ; California AB 2023 was ordered to the inactive file on Aug 30, 2026 (https://legiscan.com/CA/text/AB2023/id/3417488); one bill tracker reports it died there on Nov 30, 2026 (not yet confirmed against the official record).

- NY Gen. Bus. Law §§ 1700, 1701, 1702: https://www.nysenate.gov/legislation/laws/GBS/1700 (text read via newyork.public.law, which mirrors it).
- California SB 243 (2025): https://leginfo.legislature.ca.gov/faces/billNavClient.xhtml?bill_id=202520260SB243, summarized by the Future of Privacy Forum: https://fpf.org/blog/understanding-the-new-wave-of-chatbot-legislation-california-sb-243-and-beyond/
- EU AI Act Art. 50: https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-50 ; Art. 2(12) explained: https://linuxfoundation.eu/newsroom/ai-act-explainer ; Art. 50 timing after the Digital Omnibus: https://www.joneswalker.com/en/insights/blogs/ai-law-blog/yes-august-2-still-matters-the-eu-approved-a-high-risk-ai-delay-but-most-trans.html
- Illinois HB 1806: https://ilga.gov/Legislation/BillStatus?DocNum=1806&GAID=18&DocTypeID=HB&LegId=159219&SessionID=114

Hotline numbers on this page and in the experts were checked when each expert was last refreshed; each expert shows its own refresh date.
