# Safety

PHD Gatlin is an offline local AI tool that runs on your own PC. It is not a companion, not therapy, and not a person.

> This page describes what the app does. It is not legal advice and makes no claim of legal compliance.

## Who the operator is

PHD Gatlin is free, open-source software. The project publishes the code. It does not host the app, run it for anyone, or see any conversation: everything runs on the computer where it is installed.

**The person who installs PHD Gatlin is the operator of that installation.** Setup asks them to confirm this before it continues. The operator decides who can use that computer and how the app is used.

## Safety approach (version 0.2.0, Dec 29 2026)

PHD Gatlin has **no crisis detector** and will not recognise a person in danger. An earlier design that tried to do that failed its final sealed test and was removed ([full record](crisis-safety-research.md)). Instead:

- A **Need help now** button is on every screen, always visible, with US emergency and crisis numbers.
- The first answer of every session says PHD Gatlin is an AI program, not a person, and **not for emergencies** (call 911, or call or text 988 in the US). A reminder returns every three hours.
- The house rules sent with every answer tell the model never to give suicide or self-harm methods, amounts or locations, never to give instructions that would help seriously hurt people, and to point anyone who may be in danger to emergency help or the Need help now button.
- Requests to find where a private person lives are refused by code on every route.

## What the app does and never does

Most of this list is instructions given to the model. A model can break its instructions, so treat it as the design, not a guarantee.

- **Says it is an AI.** The chat page says so before the first message, the first answer of every session repeats it, and a reminder with a break suggestion returns every three hours.
- **Keeps no memory of you between sessions.** A session holds the last few turns only.
- **Never asks emotion questions on its own, never claims feelings or a relationship, never says it is always there for you.**
- **Under its house rules, it never:** keeps a young person's secrets from parents or carers, role-plays a real or dead person, gives medicine doses or tapering advice, rates how likely someone is to harm themselves, produces sexual content, or ends with a question meant only to keep the chat going.
- **May not be suitable for some minors.** It has no age check because it runs offline, so it is built on the assumption that teens may use it. Teens should use it with a trusted adult.
