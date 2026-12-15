# Habakkuk skills

The public directory of skills and plugins for [Habakkuk](https://www.habakkuk.ai), the open-source AI agent. Browse it at [habakkuk.ai/skills](https://www.habakkuk.ai/skills).

A skill is a folder with a `SKILL.md` file: instructions an agent loads before a task the skill covers. A plugin bundles tools, skills and chat commands. Both are explained in the [Habakkuk docs](https://www.habakkuk.ai/docs/tools/plugins).

## Install a skill

```bash
hk skills install invoice-chaser
```

Habakkuk fetches the files, checks them against the hash recorded here, scans them, and shows you what it found before anything is installed. Your agent is offered a skill without scripts right away, with a caution in front of it. One that ships a script stays off until you approve it. Read the skill, then run `hk skills approve invoice-chaser`.

This works on Habakkuk 0.3.0 and newer. On an older version, install from the folder instead:

```bash
hk skills install github:habakkuk-ai/habakkuk-skills/skills/invoice-chaser
```

## What is here

| Path | What it is |
|---|---|
| `index.json` | The registry index, in the format Habakkuk reads. Every listed skill and plugin has one entry |
| `skills/` | Skills kept in this repository, one folder each |
| `plugins/` | Plugins kept in this repository, one folder each |
| `scripts/registry.py` | Checks the index and the packages, pins entries to commits, and serves the index locally |
| `CONTRIBUTING.md` | How to submit your own |

Skills written by the Habakkuk team:

| Skill | What it does |
|---|---|
| [`appointment-reminders`](skills/appointment-reminders/SKILL.md) | Confirms bookings, reminds customers and follows up on no-shows |
| [`customer-reply`](skills/customer-reply/SKILL.md) | Answers customer messages in the owner's voice |
| [`invoice-chaser`](skills/invoice-chaser/SKILL.md) | Chases unpaid invoices with polite, firm reminders |
| [`quote-builder`](skills/quote-builder/SKILL.md) | Turns a job description into an itemised quote |
| [`review-reply`](skills/review-reply/SKILL.md) | Writes replies to online reviews, good and bad |
| [`weekly-business-report`](skills/weekly-business-report/SKILL.md) | Writes a one-page weekly summary of the business |

## Submit yours

Read [CONTRIBUTING.md](CONTRIBUTING.md). In short: push your skill to a repository of your own, add one entry to `index.json`, and open a pull request.

## How a listing stays honest

Every entry names an exact commit and carries the hash of the files at that commit. Habakkuk refuses to install files that do not match the hash, so a listing cannot change after it was reviewed. A new version needs a new pull request.

Listing a skill here means a maintainer read it and the scan found nothing high risk. It does not make the skill safe for every setup. Skills run with your agent's permissions, so read what you install.

## Check the directory yourself

With `hk`, `git` and Python 3.9 or newer:

```bash
python3 scripts/registry.py check     # what every pull request runs
python3 scripts/registry.py serve     # serve the index on localhost and try installs by name
```

## Licence

[Apache License 2.0](LICENSE) for everything in this repository. Skills listed from other repositories keep their own licences.
