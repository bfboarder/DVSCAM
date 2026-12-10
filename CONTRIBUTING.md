# Contributing

DVS CAM is a hobby project that I build alone, in my spare time, for my own shooting club. Help is welcome:
questions, bug reports, ideas, translations, card types and code.

## Questions, bugs and ideas

- Look at the [issues](https://github.com/bfboarder/DVSCAM/issues) and the
  [project board](https://github.com/users/bfboarder/projects/5) first: it may be known already.
- **A question**, or want to show your setup or a card type? Use [Discussions](https://github.com/bfboarder/DVSCAM/discussions):
  *Q&A* for questions, *Show and tell* for photos and cards.
- **Bug:** open an issue with the *Bug* form. Say whether it runs on a Raspberry Pi or Windows, which version,
  what you did and what happened. A photo of the card, a screenshot or a few lines of the log help a lot.
- **Idea:** open an issue with the *Idea* form. Say what you want to do at the range, not only how.
- **Security problem:** not in an issue; see [SECURITY.md](SECURITY.md).

## Easy ways to help

- **A translation** of the shooter pages: `python tools/check_i18n.py --new de` makes `server/i18n/de.json`;
  fill in the texts and send a pull request. See [Languages](README.md#languages).
- **A card type** that is missing: make it on the **Cards** page (Admin), download it as a file and attach it
  to an issue, with a photo of the card taken by the camera if you can. See [Your own cards](README.md#your-own-cards).
- **Test results** from a real range: distance, light, calibre, what was found and what was missed.

## Code

1. Open an issue first, or say in an existing one that you are working on it, so work is not done twice.
2. Fork the repository and branch from **`dev`**. Pull requests go to `dev`; `main` is what clubs install.
3. Set it up as in [Developing on your PC](README.md#developing-on-your-pc).
4. Before the pull request:
   - `python -m pytest`: all tests pass. A change in hole finding can change the snapshots in `tests/snapshots/`;
     then say why, and update them with `UPDATE_SNAPSHOTS=1 python -m pytest`.
   - `python tools/check_i18n.py`: new text for shooters goes through `_()` (Python), `T()` (templates) or
     `tr()` (JavaScript).
5. In the pull request, write `Fixes #N` and how you tested it (PC, Raspberry Pi, Windows build, real camera).

Some rules for the code:

- Everything in the repository is in **English**: code, comments, the site, error messages and documents. Only
  the files in `server/i18n/` and `server/templates/help/` are in other languages.
- Keep it simple and plain. The server runs on a Raspberry Pi 3B+ with packages from apt (no pip), so no new
  Python packages without a good reason.
- Never commit `config.yaml`, `esp32_arduino/src/config.h`, photos from `data/` or anything with a password.

## Licence

By contributing you agree that your work is published under the licences of this project: **AGPLv3** for the
software and **CC BY-SA 4.0** for the files in `hardware/` (see [LICENSE](LICENSE) and `hardware/LICENSE`).

Please follow the [code of conduct](CODE_OF_CONDUCT.md).
