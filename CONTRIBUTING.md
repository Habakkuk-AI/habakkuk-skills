# Submit a skill or a plugin

This directory lists skills and plugins that anyone running Habakkuk can install by name. You add yours with a pull request. A maintainer reads it, the checks run, and once it is merged it shows up on [habakkuk.ai/skills](https://www.habakkuk.ai/skills).

New to skills? A skill is a folder with a `SKILL.md` file: a name, a one-line description, then instructions in plain words. Read [Skills](https://www.habakkuk.ai/docs/agents/skills) first. Plugins are covered in [Plugins and outside skills](https://www.habakkuk.ai/docs/tools/plugins).

## Two ways to submit

**You keep it in your own repository.** Your pull request adds one entry to `index.json` that points at your repository. You stay in charge of the files. This is the usual way.

**We keep it here.** No repository of your own? Add your skill as a folder under `skills/` in your pull request and leave `index.json` alone. A maintainer lists it after the merge.

Either way, the skill has to pass the same checks.

## Before you start

- It should be useful to more than one person or business. Leave out anything that only fits your own setup.
- Write it the way you would brief a new member of staff: what to find out first, the steps, what to check, and when to stop and ask the owner.
- The name is lower-case letters, digits and hyphens, 64 characters at most, and says what the skill does: `invoice-chaser`, not `my-skill-2`. The folder name and the `name` in `SKILL.md` must be the same.
- The description says what the skill does and when to use it, on one line. Agents read only the description when they decide whether to load a skill.
- No passwords, API keys, phone numbers or customer data, in the instructions or in the examples.
- Prefer instructions over scripts. A skill that ships a script stays switched off on every install until its owner approves it, and it gets a much closer review here.
- Try it with your own agent before you send it.

## What an entry needs

Entries live in `index.json`, in the `skills` list or the `plugins` list, sorted by name:

```json
{
  "name": "pdf-forms",
  "description": "Fill in and check PDF forms.",
  "author": "Ada Example",
  "source": "github:ada-example/agent-skills/pdf-forms@3f9c1e0d2b7a4c5e8f1a2b3c4d5e6f708192a3b4",
  "sha256": "8c1f0b7a...64 characters...e2",
  "tags": ["documents", "pdf"]
}
```

| Field | Needed | What it is |
|---|---|---|
| `name` | yes | What people type after `hk skills install`. The same as the skill's own name |
| `description` | yes | One line, 200 characters at most. It is shown on the website and in `hk skills search` |
| `author` | yes | Your name, or your company's. Shown on the website |
| `source` | yes | Where the files are: `github:owner/repo/folder@commit`, with the full 40-character commit. The folder (or the repository, if the skill is the whole of it) must have the same name as the entry. Links to archives are not accepted here, because people should be able to read the exact files on GitHub before they install |
| `sha256` | yes | The tree hash of the files. See the next section |
| `version` | no | Your own version number, if you keep one |
| `tags` | no | Up to six lower-case words people might search for |

The source must hold exactly one skill or plugin. A branch or a tag is not accepted, because both can move. A commit cannot.

## Getting the commit and the tree hash

Habakkuk prints both when it installs. Push your skill, then install it from where it lives:

```bash
hk skills install github:ada-example/agent-skills/pdf-forms
```

```
pdf-forms                installed  3f9c1e0d2b7a  ~/.habakkuk/skills/pdf-forms
    source  github:ada-example/agent-skills/pdf-forms
    commit  3f9c1e0d2b7a4c5e8f1a2b3c4d5e6f708192a3b4
    sha256  8c1f0b7a...e2 (recorded in the lock file)
    files   SKILL.md
```

Copy the `commit` line to the end of your `source`, after an `@`, and the `sha256` line into `sha256`. For a plugin the command is `hk plugins install`.

The tree hash is worked out from the files themselves, not from the download, so it is the same whether the skill comes from GitHub, an archive or a folder on your disk. If you change any file, the hash changes and the entry needs both the new commit and the new hash. When someone installs your skill by name, Habakkuk compares the files it fetched with this hash and installs nothing if they differ.

The install also puts the skill on your own machine, which is a good chance to try it. `hk skills remove pdf-forms` takes it out again.

## What the scan rejects

Habakkuk reads every file of a package before it installs it. The same scan runs on your pull request.

These findings are high risk. A package with one of them is not listed:

| Finding | What it looks for |
|---|---|
| `pipe-to-shell` | A download piped straight into a shell or interpreter, such as `curl ... \| sh` |
| `obfuscation` | Code hidden in an encoding: `base64 -d \| sh`, `eval` of decoded data, long runs of base64 or `\x` escapes |
| `env-exfiltration` | Reading the whole environment in a file that also uses the network |
| `credential-files` | Reading SSH keys, cloud or git credentials, or the keychain in a file that also uses the network |
| `binary` | A compiled program (ELF, Mach-O or PE) |

These findings do not block the check, but they stop a normal install until the user passes `-y`, so a maintainer will ask you why they are needed and will usually ask you to remove them:

| Finding | What it looks for |
|---|---|
| `write-outside` | Writing, copying or deleting outside the package folder: the home folder, system folders, shell profiles, scheduled jobs, login keys |
| `privilege` | `sudo`, or making a file run with its owner's rights |

The scan reads Markdown too, so a risky command in an example inside `SKILL.md` is flagged like one in a script. Describe the step in words instead.

The scan is a tripwire, not a guarantee. A maintainer also reads the skill and will turn down one that:

- tells the agent to hide something from its owner, to ignore its other instructions, or to act without asking where asking is the norm;
- sends data anywhere the user would not expect;
- asks for passwords, keys or payment details;
- pretends to come from someone else, or copies another author's work without their licence allowing it;
- is an advert with instructions attached.

## What the checks do

Every pull request runs `scripts/registry.py check` with a fresh build of Habakkuk:

1. `index.json` parses, has only the fields above, and is sorted by name.
2. Each folder under `skills/` and `plugins/` has its marker file, and its name matches.
3. Each folder installs from the checkout, and the scan reports nothing high risk.
4. Each entry is installed by name, the way a user would: the source resolves, the files match `sha256`, the package's name matches the entry, and the scan reports nothing high risk.

To run the same checks yourself, from the root of this repository, with `hk` installed:

```bash
python3 scripts/registry.py check
```

## Changing or removing a listing

To publish a new version, push it, install it again to get the new commit and tree hash, and send a pull request that changes `source` and `sha256`. People who already installed the skill get the change with `hk skills update`, which shows them the difference before anything is replaced.

To take a listing down, send a pull request that removes the entry, or open an issue.

## Reporting a problem with a listing

If a listed skill or plugin does something harmful, do not open a public issue. Write to security@habakkuk.ai or use GitHub's private vulnerability report on this repository. We remove a harmful listing first and discuss it afterwards.

## Licence

Skills kept in this repository are under the [Apache License 2.0](LICENSE), and by adding one you agree to share it under that licence. A skill kept in your own repository stays under your licence, which must let other people use and share it; say which licence it is in your repository.

## For maintainers

A pull request that adds or changes a folder here cannot carry its own index entry, because the entry needs the commit the folder was merged in. After the merge:

```bash
git pull
python3 scripts/registry.py pin --author "Their Name" --tags invoices,payments new-skill-name
python3 scripts/registry.py check
git commit -am "index: list new-skill-name" && git push
```

`pin` points every entry for a folder in this repository at the newest commit that touched the folder and records its tree hash. For a folder that is already listed, plain `python3 scripts/registry.py pin` is enough.

`python3 scripts/registry.py serve` serves the index on localhost, so you can try `hk skills install NAME` against it before anything is published. It prints the two lines to add to `config.yaml`.

The website shows a copy of `index.json`. After the index changes, run `pnpm pull-skills` in the website repository and deploy it.
