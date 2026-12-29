# Contributing

Thanks for helping. Most help starts with an issue.

## Report a bug

Use [Report a bug](../../issues/new?template=bug.yml). Say your version, what you did, what you expected and what happened. Attach a support log if you can (**Menu > Save log for support**), after checking it for anything private.

## Suggest an improvement

Use [Suggest an improvement](../../issues/new?template=idea.yml). Say what you were trying to do and what got in the way.

## Belts

Expert belts live in their own repo: [expert-belts](https://github.com/indicaindependent/expert-belts). Report a wrong expert answer there.

## Code

1. Open an issue first for anything bigger than a typo, so we can agree on the approach.
2. Run every offline test before you open a pull request: `python3 tests/run_<name>_offline.py` for each file in `tests/`.
3. Pull requests run the same tests, build the installer and install it on a real Windows runner. All checks must pass.
4. Keep the plain language: PHD Gatlin is an offline local AI tool. Don't promise speeds, and don't add network requests the person didn't start.
5. Contributions are under Apache-2.0.

## Security problems

Don't open an issue. See [SECURITY.md](SECURITY.md).
